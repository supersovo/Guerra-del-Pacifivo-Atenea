"""Catálogo del juego: carga, valida y convierte los JSON de la carpeta datos/.

Los archivos usan unidades cómodas para quien diseña (segundos, casillas,
casillas por segundo); aquí se convierten a los enteros de la simulación
(ticks y subunidades). El catálogo también calcula una huella (hash) de los
datos: servidor y clientes deben tener el mismo contenido para jugar juntos.
"""

import copy
import hashlib
import json
from pathlib import Path

from .. import rutas
from ..sim.constantes import AFP, EFP, HFP, TICKS, TILE, XPF, sub, ticks, vel
from ..sim.mapa import NOMBRES_TERRENO

ARCHIVOS = ("tablas.json", "unidades.json", "edificios.json", "mejoras.json",
            "habilidades.json", "facciones.json")

# Campos que modifican las estadísticas de un tipo (investigaciones y bonificaciones).
CAMPOS_ESTATICOS = {
    "danio", "danio_pct", "armadura", "alcance", "vida", "vida_pct", "velocidad_pct", "ataque_vel_pct",
    "vision", "curacion_pct", "energia_max", "salpicadura", "carga_pct", "costo_pct",
}
# Lo que una investigación del hospital agrega a la sanidad del jugador.
CAMPOS_SANIDAD = {"equipos", "segundos_herido", "vida_al_volver"}
# Campos de los efectos temporales (auras y habilidades).
CAMPOS_DINAMICOS = {
    "danio_pct", "armadura", "velocidad_pct", "ataque_vel_pct", "alcance", "regeneracion",
    "inmortal", "ignora_altura", "camuflaje", "cuerpo_a_cuerpo",
}
CLASES_BIOLOGICAS = ("infanteria", "caballeria")
CLASES_MECANICAS = ("artilleria", "naval")
TIPOS_HABILIDAD = {
    "orden_reparar", "menu_construir", "emplazar", "descargar", "sabotaje", "mina",
    "demolicion", "revelar", "potenciar_area", "potenciar_propio", "bombardeo",
    "curar_area", "golpe", "montar", "desmontar",
}
OBJETIVOS_HABILIDAD = {"ninguno", "punto", "unidad_enemiga", "edificio_enemigo", "propio"}


class ContenidoError(Exception):
    """Error en los archivos de datos (se informa con el archivo y la clave)."""


def _lista(v):
    if v is None:
        return None
    return tuple(v)


def _costo(d):
    """(dinero, agua). El salitre se vende en el cuartel general a 1 $ por unidad, así que
    todo se paga en dinero; se acepta la clave antigua "salitre" de los datos propios."""
    c = d.get("costo", {})
    return int(c.get("dinero", c.get("salitre", 0))), int(c.get("agua", 0))


class Filtro:
    """A qué unidades o edificios se aplica un efecto."""

    __slots__ = ("clases", "categorias", "excluir", "armas", "unidades", "edificios",
                 "capa", "biologica")

    def __init__(self, d=None):
        d = d or {}
        self.clases = _lista(d.get("clases"))
        self.categorias = _lista(d.get("categorias"))
        self.excluir = _lista(d.get("excluir_categorias"))
        self.armas = _lista(d.get("armas"))
        self.unidades = _lista(d.get("unidades"))
        self.edificios = _lista(d.get("edificios"))
        self.capa = d.get("capa")
        self.biologica = d.get("biologica")

    def unidad(self, t):
        if self.edificios is not None:
            return False
        if self.unidades is not None and t.id not in self.unidades:
            return False
        if self.clases is not None and t.clase not in self.clases:
            return False
        if self.categorias is not None and t.categoria not in self.categorias:
            return False
        if self.excluir is not None and t.categoria in self.excluir:
            return False
        if self.armas is not None and (t.arma is None or t.arma.tipo not in self.armas):
            return False
        if self.capa is not None and t.capa_nombre != self.capa:
            return False
        if self.biologica is not None and bool(self.biologica) != t.biologica:
            return False
        return True

    def edificio(self, t):
        if self.edificios is not None:
            return t.id in self.edificios
        return self.clases is not None and "edificio" in self.clases


class Efecto:
    __slots__ = ("campo", "suma", "filtro")

    def __init__(self, d, permitidos, donde):
        self.campo = d.get("campo")
        if self.campo not in permitidos:
            raise ContenidoError(f"{donde}: campo de efecto desconocido '{self.campo}'")
        self.suma = d.get("suma", 0)
        self.filtro = Filtro(d.get("objetivo"))


class Arma:
    __slots__ = ("tipo", "danio", "alcance", "alcance_min", "enfriamiento", "objetivos",
                 "salpicadura", "vel_proyectil", "cep")

    def __init__(self, d, donde, multiplicadores):
        self.tipo = d.get("tipo")
        if self.tipo not in multiplicadores:
            raise ContenidoError(f"{donde}: tipo de arma desconocido '{self.tipo}'")
        self.danio = int(d.get("danio", 0))
        self.alcance = sub(d.get("alcance", 0.3))
        self.alcance_min = sub(d.get("alcance_min", 0))
        self.enfriamiento = max(1, ticks(d.get("enfriamiento", 1.0)))
        self.objetivos = d.get("objetivos", "tierra")
        if self.objetivos not in ("tierra", "agua", "ambos"):
            raise ContenidoError(f"{donde}: 'objetivos' debe ser tierra, agua o ambos")
        self.salpicadura = sub(d.get("salpicadura", 0))
        p = d.get("proyectil", 0)
        self.vel_proyectil = vel(p) if p else 0
        # error circular probable (casillas por casilla de distancia): la granada no cae en el
        # blanco sino desviada (sim/balistica.py); 0 = tiro directo
        self.cep = sub(d.get("cep", 0))
        if self.cep and not self.vel_proyectil:
            raise ContenidoError(f"{donde}: 'cep' solo vale para armas con 'proyectil'")


class TipoUnidad:
    es_edificio = False

    def __init__(self, uid, d, tablas):
        donde = f"unidades.json:{uid}"
        self.id = uid
        self.idx = -1
        self.nombre = d.get("nombre", uid)
        self.descripcion = d.get("descripcion", "")
        self.historia = d.get("historia", "")
        self.clase = d.get("clase", "infanteria")
        if self.clase not in tablas["clases_armadura"]:
            raise ContenidoError(f"{donde}: clase de armadura desconocida '{self.clase}'")
        self.categoria = d.get("categoria", "infanteria")
        self.faccion = d.get("faccion")
        self.heroe = bool(d.get("heroe", False))
        self.costo = _costo(d)
        self.poblacion = int(d.get("poblacion", 1))
        self.espacio = int(d.get("espacio", self.poblacion))
        self.tiempo = max(1, ticks(d.get("tiempo", 10)))
        self.vida = int(d.get("vida", 1))
        self.armadura = int(d.get("armadura", 0))
        self.velocidad = vel(d.get("velocidad", 1.5))
        self.vision = float(d.get("vision", 7))
        self.radio = sub(d.get("radio", 0.3))
        self.capa_nombre = d.get("capa", "tierra")
        if self.capa_nombre not in ("tierra", "agua"):
            raise ContenidoError(f"{donde}: capa debe ser 'tierra' o 'agua'")
        self.capa = 0 if self.capa_nombre == "tierra" else 1
        self.arma = Arma(d["arma"], donde, tablas["multiplicadores"]) if d.get("arma") else None
        # arma blanca de reserva (el corvo del roto): golpea cuerpo a cuerpo con su propio daño y
        # su cadencia; con el efecto "cuerpo_a_cuerpo" (¡Al corvo!) la unidad busca el choque
        bl = d.get("arma_blanca")
        self.blanca = Arma(bl, donde + ".arma_blanca", tablas["multiplicadores"]) if bl else None
        if self.blanca is not None and (self.arma is None or self.blanca.vel_proyectil):
            raise ContenidoError(f"{donde}: 'arma_blanca' necesita un 'arma' principal y no lleva proyectil")
        self.trabajador = bool(d.get("trabajador", False))
        self.produce_en = d.get("produce_en")
        self.requisitos = tuple(d.get("requisitos", []))
        self.habilidades = tuple(d.get("habilidades", []))
        self.pasivas = d.get("pasivas", {}) or {}
        en = d.get("energia")
        if en:
            self.energia_max = int(round(en.get("max", 200) * EFP))
            self.energia_ini = int(round(en.get("inicial", 50) * EFP))
            self.energia_regen = int(round(en.get("regen", 0.625) * EFP / TICKS))
        else:
            self.energia_max = self.energia_ini = self.energia_regen = 0
        cu = d.get("curar")
        if cu:
            self.curar_ritmo = int(round(cu.get("ritmo", 8) * HFP / TICKS))
            self.curar_alcance = sub(cu.get("alcance", 2))
            self.curar_costo = int(round(cu.get("costo_energia", 0.5) * EFP))
            self.curar_busqueda = sub(cu.get("busqueda", 7))
        else:
            self.curar_ritmo = 0
            self.curar_alcance = self.curar_costo = self.curar_busqueda = 0
        self.capacidad = int(d.get("transporte", 0))
        em = d.get("emplazar")
        self.emplazar = ticks(em.get("tiempo", 2.0)) if em else 0
        au = d.get("aura")
        if au:
            self.aura_radio = sub(au.get("radio", 8))
            self.aura_efectos = tuple(Efecto(e, CAMPOS_DINAMICOS, donde + ".aura")
                                      for e in au.get("efectos", []))
        else:
            self.aura_radio = 0
            self.aura_efectos = ()
        self.atajo = (d.get("atajo") or "").upper()[:1]
        self.sprite = d.get("sprite", {})
        self.biologica = self.clase in CLASES_BIOLOGICAS
        self.mecanica = self.clase in CLASES_MECANICAS
        p = self.pasivas
        self.detector = sub(p["detector"].get("radio", 7)) if "detector" in p else 0
        self.camuflaje = "camuflaje" in p
        self.camuflaje_quieto = ticks(p["camuflaje_quieto"].get("segundos", 3)) if "camuflaje_quieto" in p else 0
        self.cuadro = int(p["cuadro"].get("reduccion", 50)) if "cuadro" in p else 0
        # curtido en el desierto (el roto): bebe menos de la cantimplora al sol
        self.consumo_agua_pct = int(p["curtido"].get("consumo_pct", 50)) if "curtido" in p else 100
        if self.consumo_agua_pct <= 0:
            raise ContenidoError(f"{donde}: 'curtido.consumo_pct' debe ser positivo")
        if "carga" in p:
            self.carga_bonus = int(p["carga"].get("bonus", 100))
            self.carga_ticks = ticks(p["carga"].get("segundos", 1.5))
        else:
            self.carga_bonus = 0
            self.carga_ticks = 0
        self.bonus_edificios = int(p["bonus_edificios"].get("pct", 0)) if "bonus_edificios" in p else 0
        self.no_adquiere = "no_adquiere" in p
        # actúa sola (los camilleros): no recibe órdenes del jugador ni entra en la selección por recuadro
        self.autonomo = "autonomo" in p
        if "constructor" in p:
            self.construye = tuple(p["constructor"].get("edificios", []))
            self.vel_construccion = int(p["constructor"].get("velocidad", 100))
        else:
            self.construye = ()
            self.vel_construccion = 100
        # se convierte en un edificio (la ambulancia monta el hospital de sangre): lo levanta
        # como una obra y, al terminarla, queda dentro de él hasta que se desmonte
        self.monta = d.get("monta")
        if self.monta and self.monta not in self.construye:
            self.construye = self.construye + (self.monta,)
        # carreta de agua: la pipa (en 1/AFP de punto), el radio en que da de beber y cuánto da
        # por tick a cada soldado
        es = d.get("estanque")
        if es:
            self.estanque_cap = int(es.get("capacidad", 2000)) * AFP
            self.estanque_radio = sub(es.get("radio", 4))
            self.estanque_reparto = int(round(float(es.get("reparto", 5)) * AFP / TICKS))
            if self.estanque_cap <= 0 or self.estanque_reparto <= 0:
                raise ContenidoError(f"{donde}: 'estanque' necesita capacidad y reparto positivos")
        else:
            self.estanque_cap = self.estanque_radio = self.estanque_reparto = 0
        # observador adelantado (espía, baqueano): la artillería propia que tira cerca de él
        # dispersa la mitad
        self.observador = sub(p["observador"].get("radio", 6)) if "observador" in p else 0
        self.sed = None             # parámetros de la sed (tablas.json): los completa el catálogo
        self.forma_filas = False    # infantería de fusil que forma en línea, guerrilla o cuadro
        self.cubre = False          # se pone a cubierto junto a rocas, ruinas y árboles


class TipoEdificio:
    es_edificio = True
    blanca = None
    clase = "edificio"
    categoria = "edificio"
    biologica = False
    mecanica = True
    heroe = False
    capa = 0
    capa_nombre = "tierra"

    def __init__(self, eid, d, tablas):
        donde = f"edificios.json:{eid}"
        self.id = eid
        self.idx = -1
        self.nombre = d.get("nombre", eid)
        self.descripcion = d.get("descripcion", "")
        self.historia = d.get("historia", "")
        self.faccion = d.get("faccion")
        tam = d.get("tamano", [2, 2])
        self.ancho, self.alto = int(tam[0]), int(tam[1])
        self.vida = int(d.get("vida", 500))
        self.armadura = int(d.get("armadura", 1))
        self.costo = _costo(d)
        self.tiempo = max(1, ticks(d.get("tiempo", 30)))
        self.poblacion = int(d.get("poblacion", 0))
        self.deposito = bool(d.get("deposito", False))
        self.vision = float(d.get("vision", 7))
        self.produce = tuple(d.get("produce", []))
        self.investiga = tuple(d.get("investiga", []))
        self.requisitos = tuple(d.get("requisitos", []))
        self.menu = d.get("menu", "basico")
        self.atajo = (d.get("atajo") or "").upper()[:1]
        self.sobre_recurso = d.get("sobre_recurso")
        self.costero = bool(d.get("costero", False))
        self.arma = Arma(d["arma"], donde, tablas["multiplicadores"]) if d.get("arma") else None
        self.detector = sub(d.get("detector", 0))
        g = d.get("guarnicion")
        if g:
            self.guarnicion = int(g.get("capacidad", 4))
            self.guarnicion_alcance = sub(g.get("alcance_extra", 1))
            self.guarnicion_categorias = tuple(g.get("categorias", ["infanteria"]))
            self.guarnicion_clases = tuple(g.get("clases", ["infanteria"]))
            # "trinchera": se ven asomados tras el parapeto; "techo": suben al techo y disparan desde arriba
            self.guarnicion_vista = g.get("vista", "trinchera")
            if self.guarnicion_vista not in ("trinchera", "techo"):
                raise ContenidoError(f"{donde}: 'guarnicion.vista' debe ser 'trinchera' o 'techo'")
        else:
            self.guarnicion = 0
            self.guarnicion_alcance = 0
            self.guarnicion_categorias = ()
            self.guarnicion_clases = ()
            self.guarnicion_vista = None
        r = d.get("regeneracion")
        if r:
            self.regen_radio = sub(r.get("radio", 5))
            self.regen_hps = float(r.get("ritmo", 1.0))
        else:
            self.regen_radio = 0
            self.regen_hps = 0.0
        c = d.get("camilleros")
        if c:
            self.camilleros = int(c.get("equipos", 2))
            self.recuperacion = max(1, ticks(c.get("recuperacion", 20)))
            self.reposicion = max(1, ticks(c.get("reposicion", 30)))
            self.vida_al_volver = max(1, min(100, int(c.get("vida_al_volver", 50))))
        else:
            self.camilleros = 0
            self.recuperacion = self.reposicion = 0
            self.vida_al_volver = 100
        # unidad en que se convierte al desmontarse (el hospital de sangre vuelve a ser ambulancia);
        # solo esa unidad lo levanta: los trabajadores no lo construyen
        self.desmonta_en = d.get("desmonta_en")
        self.desmontar_ticks = 0     # lo que tarda en desmontarse (de su habilidad, al validar)
        en = d.get("energia")
        if en:
            self.energia_max = int(round(en.get("max", 200) * EFP))
            self.energia_ini = int(round(en.get("inicial", 50) * EFP))
            self.energia_regen = int(round(en.get("regen", 0.6) * EFP / TICKS))
        else:
            self.energia_max = self.energia_ini = self.energia_regen = 0
        self.habilidades = tuple(d.get("habilidades", []))
        self.sprite = d.get("sprite", {})
        self.radio = max(self.ancho, self.alto) * TILE // 2
        # fuente de agua: la tropa bebe y las carretas llenan la pipa a su lado
        a = d.get("abastece")
        if a:
            self.abastece_radio = sub(a.get("radio", 3))
            self.abastece_tropa = int(round(float(a.get("tropa", 10)) * AFP / TICKS))
            self.abastece_pipa = int(round(float(a.get("pipa", 50)) * AFP / TICKS))
        else:
            self.abastece_radio = self.abastece_tropa = self.abastece_pipa = 0


class Mejora:
    def __init__(self, mid, d):
        donde = f"mejoras.json:{mid}"
        self.id = mid
        self.idx = -1
        self.nombre = d.get("nombre", mid)
        self.descripcion = d.get("descripcion", "")
        self.edificio = d.get("edificio")
        self.costo = _costo(d)
        self.tiempo = max(1, ticks(d.get("tiempo", 60)))
        self.previa = d.get("previa")
        self.requisitos = tuple(d.get("requisitos", []))
        self.efectos = tuple(Efecto(e, CAMPOS_ESTATICOS, donde) for e in d.get("efectos", []))
        self.sanidad = {}
        for k, v in d.get("sanidad", {}).items():
            if k not in CAMPOS_SANIDAD:
                raise ContenidoError(f"{donde}: campo de sanidad desconocido '{k}'")
            self.sanidad[k] = int(v)
        self.atajo = (d.get("atajo") or "").upper()[:1]


class Grado:
    """Un grado de veteranía: experiencia necesaria, bonos y nombre."""

    __slots__ = ("nivel", "nombre", "umbral", "rango", "efectos", "fallo_altura_pct", "emplazar_pct",
                 "regeneracion")

    def __init__(self, nivel, d, donde):
        self.nivel = nivel
        self.nombre = d.get("nombre", f"Grado {nivel}")
        self.umbral = int(d.get("umbral", 0))
        self.rango = d.get("rango", "Soldado")
        self.efectos = tuple(Efecto(e, CAMPOS_ESTATICOS, donde) for e in d.get("efectos", []))
        self.fallo_altura_pct = int(d.get("fallo_altura_pct", 100))
        self.emplazar_pct = int(d.get("emplazar_pct", 0))
        self.regeneracion = float(d.get("regeneracion", 0.0))


class Veterania:
    """Cómo aprende la tropa: grados, fuentes de experiencia e instrucción (tablas.json)."""

    def __init__(self, d):
        donde = "tablas.json:veterania"
        grados = d.get("grados") or [{"nombre": "Recluta", "umbral": 0}]
        self.grados = tuple(Grado(i, g, f"{donde}.grados[{i}]") for i, g in enumerate(grados))
        for a, b in zip(self.grados, self.grados[1:]):
            if b.umbral <= a.umbral:
                raise ContenidoError(f"{donde}: los umbrales de los grados deben crecer")
        self.maximo = len(self.grados) - 1
        x = d.get("experiencia", {})
        self.edificios_pct = int(x.get("edificios_pct", 50))
        self.fogueo_pct = int(x.get("fogueo_pct", 25))
        self.curacion_xp = int(round(float(x.get("curacion_por_vida", 0.5)) * XPF))
        enc = x.get("encuadramiento", {})
        self.encuadre_radio = sub(enc.get("radio", 4))
        self.encuadre_pct = int(enc.get("pct", 50))
        self.heroe_pct = int(x.get("heroe_pct", 25))
        ins = x.get("instruccion", {})
        self.instruccion_mejora = ins.get("mejora")
        self.instruccion_radio = sub(ins.get("radio", 6))
        self.instruccion_xp = int(round(float(ins.get("por_segundo", 1.0)) * XPF))
        self.regen_tras = ticks(x.get("regeneracion_tras", 10))

    def umbral(self, tipo, nivel):
        """Experiencia interna (en 1/XPF) que necesita una unidad de ese tipo para el grado."""
        return tipo.valor * self.grados[nivel].umbral * XPF // 100


class Sed:
    """La sed de la tropa en la pampa y el salar (tablas.json, "sed").

    El agua se mide en 1/AFP de punto y la fatiga en centésimas de tick al sol sin agua: cada
    tick sin agua en una casilla de calor suma el calor de la casilla (pampa 100, salar 150) y,
    a la sombra, solo una parte. Al pasar el umbral del golpe de calor, la unidad pierde vida."""

    def __init__(self, d):
        donde = "tablas.json:sed"
        self.cantimplora = int(d.get("cantimplora", 100)) * AFP
        self.consumo = int(round(float(d.get("consumo", 0.5)) * AFP / TICKS))
        self.combate = ticks(d.get("combate", 1.5))
        self.calor = {}
        for nombre, pct in (d.get("calor") or {}).items():
            if nombre.startswith("_"):
                continue
            if nombre not in NOMBRES_TERRENO.values():
                raise ContenidoError(f"{donde}.calor: terreno desconocido '{nombre}'")
            if not 0 <= int(pct) <= 255:
                raise ContenidoError(f"{donde}.calor: el calor de '{nombre}' va de 0 a 255 %")
            self.calor[nombre] = int(pct)
        self.velocidad_pct = int(d.get("velocidad_pct", -25))
        self.enfriamiento_pct = int(d.get("enfriamiento_pct", 100))
        self.golpe_calor = ticks(d.get("golpe_calor", 30)) * 100
        self.danio_calor = int(round(float(d.get("danio_calor", 0.5)) * HFP / TICKS))
        self.recuperacion = int(round(float(d.get("recuperacion", 2)) * 100))
        self.alivio = int(round(float(d.get("alivio", 4)) * 100))
        self.sombra_pct = int(d.get("sombra_pct", 30))
        self.aviso = ticks(d.get("aviso", 20))
        self.excluir = tuple(d.get("excluir_categorias", ["trabajador"]))
        if self.cantimplora <= 0 or self.consumo <= 0 or self.golpe_calor <= 0:
            raise ContenidoError(f"{donde}: cantimplora, consumo y golpe_calor deben ser positivos")
        if not 0 <= self.sombra_pct <= 100:
            raise ContenidoError(f"{donde}: 'sombra_pct' va de 0 a 100")


class Formacion:
    """Formación táctica de la infantería de fusil (tablas.json, "formaciones")."""

    __slots__ = ("id", "codigo", "nombre", "descripcion", "atajo", "cadencia_pct", "velocidad_pct",
                 "danio_pct", "recibido", "inmune_carga")

    def __init__(self, fid, codigo, d, multiplicadores):
        donde = f"tablas.json:formaciones.{fid}"
        self.id = fid
        self.codigo = codigo
        self.nombre = d.get("nombre", fid)
        self.descripcion = d.get("descripcion", "")
        self.atajo = (d.get("atajo") or "").upper()[:1]
        self.cadencia_pct = int(d.get("cadencia_pct", 0))
        self.velocidad_pct = int(d.get("velocidad_pct", 0))
        self.danio_pct = int(d.get("danio_pct", 0))
        self.recibido = {}
        for tipo, pct in (d.get("recibido_pct") or {}).items():
            if tipo not in multiplicadores:
                raise ContenidoError(f"{donde}.recibido_pct: tipo de ataque desconocido '{tipo}'")
            self.recibido[tipo] = int(pct)
        self.inmune_carga = bool(d.get("inmune_carga", False))
        if self.cadencia_pct <= -100 or self.velocidad_pct <= -100:
            raise ContenidoError(f"{donde}: cadencia y velocidad no pueden bajar al -100 %")


class Balistica:
    """Dispersión de la artillería y viento (tablas.json, "balistica")."""

    def __init__(self, d):
        self.altura_pct = int(d.get("altura_pct", 50))
        self.observador_pct = int(d.get("observador_pct", 50))
        # deriva con el viento a toda fuerza, en subunidades por casilla de vuelo
        self.viento_max = sub(d.get("viento_max", 0.03))
        self.viento_cambio = max(TICKS, ticks(d.get("viento_cambio", 45)))


class Cobertura:
    """Cobertura natural del terreno (tablas.json, "cobertura")."""

    def __init__(self, d, multiplicadores):
        donde = "tablas.json:cobertura"
        nombres = set(NOMBRES_TERRENO.values())
        self.refugio = tuple(d.get("terrenos", ["roca", "ruinas", "tamarugo"]))
        self.sombra = tuple(d.get("sombra", ["tamarugo"]))
        for n in self.refugio + self.sombra:
            if n not in nombres:
                raise ContenidoError(f"{donde}: terreno desconocido '{n}'")
        self.ataques = tuple(d.get("ataques", ["fusil"]))
        for a in self.ataques:
            if a not in multiplicadores:
                raise ContenidoError(f"{donde}: tipo de ataque desconocido '{a}'")
        self.reduccion_pct = int(d.get("reduccion_pct", 30))
        self.clases = tuple(d.get("clases", ["infanteria"]))
        if not 0 <= self.reduccion_pct <= 100:
            raise ContenidoError(f"{donde}: 'reduccion_pct' va de 0 a 100")


class Habilidad:
    def __init__(self, hid, d, tablas):
        donde = f"habilidades.json:{hid}"
        self.id = hid
        self.nombre = d.get("nombre", hid)
        self.descripcion = d.get("descripcion", "")
        self.tipo = d.get("tipo")
        if self.tipo not in TIPOS_HABILIDAD:
            raise ContenidoError(f"{donde}: tipo de habilidad desconocido '{self.tipo}'")
        self.objetivo = d.get("objetivo", "ninguno")
        if self.objetivo not in OBJETIVOS_HABILIDAD:
            raise ContenidoError(f"{donde}: objetivo desconocido '{self.objetivo}'")
        a = d.get("alcance")
        self.alcance = sub(a) if a is not None else 0
        self.energia = int(round(d.get("energia", 0) * EFP))
        self.enfriamiento = ticks(d.get("enfriamiento", 0))
        self.radio = sub(d.get("radio", 0))
        self.duracion = ticks(d.get("duracion", 0))
        self.efectos = tuple(Efecto(e, CAMPOS_DINAMICOS, donde) for e in d.get("efectos", []))
        # la carga al arma blanca (¡Al corvo!): el lanzador busca el cuerpo a cuerpo y rompe filas
        self.cuerpo_a_cuerpo = any(e.campo == "cuerpo_a_cuerpo" for e in self.efectos)
        self.danio = int(d.get("danio", 0))
        self.tipo_danio = d.get("tipo_danio", "explosivo")
        if self.tipo_danio not in tablas["multiplicadores"]:
            raise ContenidoError(f"{donde}: tipo de daño desconocido '{self.tipo_danio}'")
        self.cantidad = int(d.get("cantidad", 0))
        self.proyectiles = int(d.get("proyectiles", 0))
        self.dispersion = sub(d.get("dispersion", 0))
        self.retardo = ticks(d.get("retardo", 0))
        self.activacion = sub(d.get("activacion", 0.8))
        self.armado = ticks(d.get("armado", 1.0))
        self.solo_naval = bool(d.get("solo_naval", False))
        self.incluye_naval = bool(d.get("incluye_naval", False))
        self.atajo = (d.get("atajo") or "").upper()[:1]
        self.edificio = None        # "montar": el edificio que levanta quien la tiene (se completa al validar)


class Faccion:
    def __init__(self, fid, d, comunes):
        self.id = fid
        self.nombre = d.get("nombre", fid)
        self.ejercito = d.get("ejercito", self.nombre)
        self.descripcion = d.get("descripcion", "")
        self.historia = d.get("historia", "")
        self.uniforme = {k: tuple(v) for k, v in d.get("uniforme", {}).items()}
        # colores propios de cada arma (zapadores, dinamiteros, granaderos, cazadores...)
        self.uniformes = {forma: {k: tuple(v) for k, v in colores.items()}
                          for forma, colores in d.get("uniformes", {}).items()}
        self.bandera = d.get("bandera", fid)
        self.unidades = tuple(comunes["unidades"]) + tuple(d.get("unidades", []))
        self.edificios = tuple(comunes["edificios"]) + tuple(d.get("edificios", []))
        self.nombres = dict(d.get("nombres", {}))
        self.bonificaciones = []
        for i, b in enumerate(d.get("bonificaciones", [])):
            efs = tuple(Efecto(e, CAMPOS_ESTATICOS, f"facciones.json:{fid}.bonificaciones[{i}]")
                        for e in b.get("efectos", []))
            self.bonificaciones.append((b.get("nombre", ""), b.get("descripcion", ""), efs))
        self.heroes = ()

    def efectos_iniciales(self):
        out = []
        for _n, _d, efs in self.bonificaciones:
            out.extend(efs)
        return out


class Catalogo:
    """Todo el contenido del juego, ya validado."""

    def __init__(self, carpeta=None):
        carpeta = Path(carpeta) if carpeta else rutas.dir_datos()
        crudos = {}
        h = hashlib.sha256()
        for nombre in ARCHIVOS:
            ruta = carpeta / nombre
            try:
                texto = ruta.read_text(encoding="utf-8")
            except OSError as e:
                raise ContenidoError(f"No se pudo leer {ruta}: {e}") from e
            try:
                crudos[nombre] = json.loads(texto)
            except json.JSONDecodeError as e:
                raise ContenidoError(f"{nombre}: JSON inválido (línea {e.lineno}): {e.msg}") from e
            h.update(nombre.encode())
            h.update(json.dumps(crudos[nombre], sort_keys=True, ensure_ascii=False).encode("utf-8"))
        self.huella = h.hexdigest()[:16]
        self.carpeta = carpeta

        t = crudos["tablas.json"]
        self.tablas = t
        self.multiplicadores = {k: dict(v) for k, v in t["multiplicadores"].items()}
        self.nombres_ataque = t.get("nombres_ataque", {})
        self.nombres_armadura = t.get("nombres_armadura", {})
        self.fallo_altura = int(t.get("fallo_por_altura", 30))
        self.poblacion_maxima = int(t.get("poblacion_maxima", 200))
        ri = t.get("recursos_iniciales", {})
        self.recursos_iniciales = (int(ri.get("dinero", ri.get("salitre", 100))), int(ri.get("agua", 0)))
        self.trabajadores_iniciales = int(t.get("trabajadores_iniciales", 6))
        self.carga_salitre = int(t.get("carga_salitre", 5))
        self.ticks_salitre = ticks(t.get("tiempo_extraccion_salitre", 2.5))
        self.carga_agua = int(t.get("carga_agua", 4))
        self.ticks_agua = ticks(t.get("tiempo_extraccion_agua", 1.5))
        self.carga_agua_agotada = int(t.get("carga_agua_agotada", 1))
        self.minas_maximas = int(t.get("minas_maximas", 15))
        self.ticks_herido = ticks(t.get("segundos_herido", 40))
        self.dist_recursos_cuartel = int(t.get("distancia_minima_recursos_cuartel", 3))
        self.veterania = Veterania(t.get("veterania", {}))
        self.sed = Sed(t.get("sed", {}))
        self.balistica = Balistica(t.get("balistica", {}))
        self.cobertura = Cobertura(t.get("cobertura", {}), self.multiplicadores)
        fo = t.get("formaciones", {})
        self.formacion_filtro = Filtro(fo.get("pueden"))
        self.formaciones = {}
        for fid, fd in fo.items():
            if fid.startswith("_") or fid == "pueden":
                continue
            self.formaciones[fid] = Formacion(fid, len(self.formaciones) + 1, fd, self.multiplicadores)
        # por código (el que viaja en la instantánea): 0 = sin formación
        self.formaciones_codigo = (None,) + tuple(self.formaciones.values())

        def sin_comentarios(d):
            return {k: v for k, v in d.items() if not k.startswith("_")}

        self.unidades = {k: TipoUnidad(k, v, t) for k, v in sin_comentarios(crudos["unidades.json"]).items()}
        self.edificios = {k: TipoEdificio(k, v, t) for k, v in sin_comentarios(crudos["edificios.json"]).items()}
        self.mejoras = {k: Mejora(k, v) for k, v in sin_comentarios(crudos["mejoras.json"]).items()}
        self.habilidades = {k: Habilidad(k, v, t) for k, v in sin_comentarios(crudos["habilidades.json"]).items()}
        fac = crudos["facciones.json"]
        comunes = fac.get("_comunes", {"unidades": [], "edificios": []})
        self.facciones = {k: Faccion(k, v, comunes) for k, v in sin_comentarios(fac).items()}

        # Índices estables para la red: unidades y edificios en el orden de los archivos.
        self.tipos = []
        for tu in self.unidades.values():
            tu.idx = len(self.tipos)
            self.tipos.append(tu)
        for te in self.edificios.values():
            te.idx = len(self.tipos)
            self.tipos.append(te)
        for i, m in enumerate(self.mejoras.values()):
            m.idx = i
        self.tipos_por_id = {tp.id: tp for tp in self.tipos}
        for tu in self.unidades.values():
            # valor de combate (lo que vale abatirla) y si aprende con la experiencia: la tropa
            # que combate o cura; no los héroes (ya son jefes), trabajadores ni camilleros
            tu.valor = max(1, tu.costo[0] + tu.costo[1])
            tu.veterania = (not tu.heroe and not tu.trabajador and not tu.autonomo
                            and (tu.arma is not None or tu.curar_ritmo > 0))
        for te in self.edificios.values():
            te.valor = max(1, te.costo[0] + te.costo[1])
        # edificios con camilleros: con cualquiera de ellos en pie, la tropa que cae queda herida
        self.hospitales = tuple(e.id for e in self.edificios.values() if e.camilleros)
        # quién tiene sed (la tropa de a pie y de a caballo; no los trabajadores ni los camilleros),
        # quién forma en línea, guerrilla o cuadro y quién se pone a cubierto
        for tu in self.unidades.values():
            if tu.biologica and tu.capa == 0 and not tu.trabajador and not tu.autonomo \
                    and tu.categoria not in self.sed.excluir:
                tu.sed = self.sed
                if tu.consumo_agua_pct != 100:
                    # curtido: su propia copia de la sed, con el consumo rebajado
                    tu.sed = copy.copy(self.sed)
                    tu.sed.consumo = max(1, self.sed.consumo * tu.consumo_agua_pct // 100)
            tu.forma_filas = bool(self.formaciones) and self.formacion_filtro.unidad(tu)
            tu.cubre = (tu.clase in self.cobertura.clases and tu.capa == 0 and not tu.trabajador
                        and not tu.autonomo)
        self.observador_max = max((tu.observador for tu in self.unidades.values()), default=0)
        self._validar()

    # ------------------------------------------------------------------
    def _validar(self):
        U, E, M, H = self.unidades, self.edificios, self.mejoras, self.habilidades
        im = self.veterania.instruccion_mejora
        if im and im not in M:
            raise ContenidoError(f"tablas.json:veterania: la instrucción usa una mejora desconocida {im}")
        if set(U) & set(E):
            raise ContenidoError(f"Ids repetidos entre unidades y edificios: {sorted(set(U) & set(E))}")
        for u in U.values():
            w = f"unidades.json:{u.id}"
            if u.produce_en is None and u.autonomo:
                pass    # los camilleros los manda el hospital, no se forman a pedido
            elif u.produce_en not in E:
                raise ContenidoError(f"{w}: 'produce_en' no es un edificio: {u.produce_en}")
            elif u.id not in E[u.produce_en].produce:
                raise ContenidoError(f"{w}: el edificio {u.produce_en} no la incluye en 'produce'")
            for r in u.requisitos:
                if r not in E:
                    raise ContenidoError(f"{w}: requisito desconocido {r}")
            for hb in u.habilidades:
                if hb not in H:
                    raise ContenidoError(f"{w}: habilidad desconocida {hb}")
            if u.faccion and u.faccion not in self.facciones:
                raise ContenidoError(f"{w}: nación desconocida {u.faccion}")
            for b in u.construye:
                if b not in E:
                    raise ContenidoError(f"{w}: 'constructor' incluye un edificio desconocido {b}")
            if u.monta and E[u.monta].desmonta_en != u.id:
                raise ContenidoError(f"{w}: 'monta' {u.monta}, pero ese edificio no se desmonta en {u.id}")
            for hb in u.habilidades:
                if H[hb].cuerpo_a_cuerpo and u.blanca is None:
                    raise ContenidoError(f"{w}: la habilidad {hb} carga al arma blanca y la unidad no tiene 'arma_blanca'")
                if H[hb].tipo == "montar":
                    if not u.monta:
                        raise ContenidoError(f"{w}: la habilidad {hb} necesita 'monta'")
                    H[hb].edificio = u.monta
        for e in E.values():
            w = f"edificios.json:{e.id}"
            for p in e.produce:
                if p not in U:
                    raise ContenidoError(f"{w}: 'produce' incluye una unidad desconocida {p}")
            for i in e.investiga:
                if i not in M:
                    raise ContenidoError(f"{w}: 'investiga' incluye una mejora desconocida {i}")
                if M[i].edificio != e.id:
                    raise ContenidoError(f"{w}: la mejora {i} declara otro edificio ({M[i].edificio})")
            for r in e.requisitos:
                if r not in E:
                    raise ContenidoError(f"{w}: requisito desconocido {r}")
            for hb in e.habilidades:
                if hb not in H:
                    raise ContenidoError(f"{w}: habilidad desconocida {hb}")
            if e.sobre_recurso not in (None, "agua"):
                raise ContenidoError(f"{w}: 'sobre_recurso' solo admite 'agua'")
            if e.desmonta_en is not None:
                if e.desmonta_en not in U or U[e.desmonta_en].monta != e.id:
                    raise ContenidoError(f"{w}: 'desmonta_en' debe ser la unidad que lo monta")
                des = [H[hb] for hb in e.habilidades if H[hb].tipo == "desmontar"]
                if not des:
                    raise ContenidoError(f"{w}: un edificio que se desmonta necesita la habilidad 'desmontar'")
                e.desmontar_ticks = max(1, des[0].duracion)
        for m in M.values():
            w = f"mejoras.json:{m.id}"
            if m.edificio not in E:
                raise ContenidoError(f"{w}: edificio desconocido {m.edificio}")
            if m.previa and m.previa not in M:
                raise ContenidoError(f"{w}: 'previa' desconocida {m.previa}")
            for r in m.requisitos:
                if r not in E:
                    raise ContenidoError(f"{w}: requisito desconocido {r}")
        for f in self.facciones.values():
            w = f"facciones.json:{f.id}"
            for u in f.unidades:
                if u not in U:
                    raise ContenidoError(f"{w}: unidad desconocida {u}")
                if U[u].faccion not in (None, f.id):
                    raise ContenidoError(f"{w}: la unidad {u} es exclusiva de {U[u].faccion}")
            for e in f.edificios:
                if e not in E:
                    raise ContenidoError(f"{w}: edificio desconocido {e}")
            for k in f.nombres:
                if k not in U and k not in E:
                    raise ContenidoError(f"{w}: 'nombres' incluye un id desconocido {k}")
            f.heroes = tuple(u for u in f.unidades if U[u].heroe)
            if "cuartel_general" not in f.edificios or "trabajador" not in f.unidades:
                raise ContenidoError(f"{w}: toda nación necesita cuartel_general y trabajador")

    # ------------------------------------------------------------------
    def nombre(self, faccion_id, tipo_id):
        f = self.facciones.get(faccion_id)
        if f and tipo_id in f.nombres:
            return f.nombres[tipo_id]
        tp = self.tipos_por_id.get(tipo_id)
        return tp.nombre if tp else tipo_id

    def disponible(self, faccion_id, tipo_id):
        f = self.facciones[faccion_id]
        return tipo_id in f.unidades or tipo_id in f.edificios

    def multiplicador(self, tipo_ataque, clase):
        return self.multiplicadores[tipo_ataque].get(clase, 100)


_cache = {}


def cargar(carpeta=None):
    """Devuelve el catálogo (se carga una sola vez por carpeta)."""
    clave = str(Path(carpeta).resolve()) if carpeta else "_defecto"
    cat = _cache.get(clave)
    if cat is None:
        cat = Catalogo(carpeta)
        _cache[clave] = cat
    return cat
