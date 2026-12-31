"""Adversario controlado por la computadora.

Juega con las mismas reglas que una persona: solo actúa mediante comandos
(los mismos que envía el cliente), que el mundo valida. Lleva la economía
(trabajadores, molinos, depósitos y expansiones, guardando el dinero de cada
obra encargada hasta que empieza y retomando las que quedaron a medio levantar
sin nadie), sigue un orden de construcción por niveles
tecnológicos, forma un ejército mixto con su batería de artillería (que marcha
detrás de la infantería, cada pieza según su alcance), investiga,
defiende su base, ataca por oleadas cada vez mayores, usa las habilidades de
sus héroes, lleva ambulancias que montan hospitales de sangre detrás de su
frente y carretas de agua con la columna en la pampa, forma a su infantería
(guerrilla en la marcha, línea en el combate, cuadro ante la caballería) y, si
el enemigo está en otra isla, embarca a su ejército.
"""

from math import isqrt

from ..sim import combate
from ..sim.azar import Azar
from ..sim.constantes import AGUA, TICKS, TIERRA, TILE
from ..sim.entidades import ATACAR_MOVER, CARGAR, CONSTRUIR, RECOLECTAR, REPARAR

# "artilleria": cuántas piezas lleva a la vez (una sola en Recluta, una sección en Soldado de línea, una
# batería en Veterano); "ultima_obra": hasta dónde sigue ORDEN_CONSTRUCCION (None: hasta el final)
DIFICULTADES = {
    "facil": {"nombre": "Recluta", "periodo": 24, "trabajadores": 12, "ataque": 12, "incremento": 6,
              "barracas": 1, "investiga": False, "expandir": False, "obras": 1, "agua": 2,
              "habilidades": False, "ambulancias": 0, "carretas": 1, "formaciones": False, "artilleria": 1,
              "ultima_obra": "parque_artilleria"},
    "normal": {"nombre": "Soldado de línea", "periodo": 12, "trabajadores": 18, "ataque": 20,
               "incremento": 8, "barracas": 2, "investiga": True, "expandir": True, "obras": 2,
               "agua": 3, "habilidades": True, "ambulancias": 1, "carretas": 1, "formaciones": True,
               "artilleria": 2, "ultima_obra": None},
    "dificil": {"nombre": "Veterano de la campaña", "periodo": 6, "trabajadores": 22, "ataque": 24,
                "incremento": 10, "barracas": 3, "investiga": True, "expandir": True, "obras": 3,
                "agua": 3, "habilidades": True, "ambulancias": 2, "carretas": 2, "formaciones": True,
                "artilleria": 4, "ultima_obra": None},
}

# Piezas del parque de artillería y su peso en la batería: dos cañones de campaña (alcance para
# batir obras y columnas) por cada ametralladora (contra la infantería que se acerca) y cada
# cañón de montaña (más barato y liviano).
MEZCLA_PIEZAS = (("canon_campana", 2), ("gatling", 1), ("artilleria_montana", 1))
# la artillería apoya a la tropa, no la reemplaza: la primera pieza llega con ocho de población del
# resto del ejército y cada diez más suman otra (hasta el cupo de la dificultad)
TROPA_PRIMERA_PIEZA = 8
TROPA_POR_PIEZA = 10

# (edificio, trabajadores mínimos, cantidad deseada); cada dificultad sigue su plan_de_obras
ORDEN_CONSTRUCCION = [
    ("barracas", 9, 1),
    ("molino_agua", 11, 1),
    ("hospital_campana", 12, 1),
    ("barracon_instruccion", 13, 1),
    ("maestranza", 14, 1),
    ("barracas", 15, 2),
    ("caballeriza", 16, 1),
    ("molino_agua", 16, 2),
    ("central_telegrafos", 17, 1),
    ("parque_artilleria", 17, 1),
    ("estado_mayor", 18, 1),
    ("reducto", 18, 1),
    ("barracas", 20, 3),
]

INVESTIGACIONES = [
    "armas_infanteria_1", "blindaje_infanteria_1", "orden_disperso", "cirugia_campana",
    "armas_caballeria_1", "herraje", "armas_infanteria_2", "blindaje_infanteria_2", "alza_mira",
    "armas_artilleria_1", "carga_sable", "manivela_rapida", "paso_trote", "blindaje_caballeria_1",
    "armas_infanteria_3", "blindaje_infanteria_3", "armas_caballeria_2", "armas_artilleria_2",
    "dinamita_alto_poder", "academia_guerra", "blindaje_caballeria_2", "botiquines",
]

# infantería propia de cada nación que forman las barracas: (uno por cada tantos infantes, tope).
# El roto, como tirador, rinde menos que el infante (su fuerza es la carga): con uno cada tres
# infantes, hasta 12, la IA chilena ganaba bastante menos que sin él.
ESPECIAL_BARRACAS = {
    "zapador": (5, 6), "torpedista": (5, 6), "montonero": (5, 12), "colorado": (5, 12),
    "roto": (5, 6),
}


def plan_de_obras(dif):
    """El orden de construcción de una dificultad: ORDEN_CONSTRUCCION hasta su "ultima_obra" (todo si
    es None), sin pedir más trabajadores de los que esa dificultad forma. Cada obra va como (edificio,
    mínimo, cantidad, rebajada), con rebajada si su mínimo se bajó a esos trabajadores. Así Fácil,
    con 12, llega al Parque de Artillería; a Normal y a Difícil no les cambia nada."""
    tope = dif["trabajadores"]
    plan = []
    for tid, minimo, cantidad in ORDEN_CONSTRUCCION:
        plan.append((tid, min(minimo, tope), cantidad, minimo > tope))
        if tid == dif["ultima_obra"]:
            break
    return plan


class IA:
    def __init__(self, mundo, p, dificultad="normal"):
        self.m = mundo
        self.p = p
        self.j = mundo.jugadores[p]
        self.dif = DIFICULTADES.get(dificultad, DIFICULTADES["normal"])
        self.plan = plan_de_obras(self.dif)
        self.azar = Azar(mundo.semilla * 31 + p * 977 + 5)
        self.umbral = self.dif["ataque"]
        self.oleadas = 0
        self.atacando = set()
        self.convalecientes = set()     # veteranos replegados al hospital hasta curarse
        self.montados = {}              # hospital de sangre -> tick en que quedó montado
        self.llenando = set()           # carretas de agua que fueron a llenar la pipa
        self.calor_mapa = 0             # % del terreno pisable con calor (pampa, salar)
        self.objetivo = None
        self.naval = None
        self.reunion = None
        self.ultimo_reconocimiento = -9999
        self.zonas_mineras = []
        self.expansiones = []
        self.reserva = (0, 0)
        self.reserva_pieza = False      # la reserva es la de una pieza de artillería
        self._cache_lugar = {}
        self.gasto = [0, 0]
        self.vetados = set()
        self.pedidos = {}
        self.ocupados = set()           # trabajadores que ya recibieron una obra en esta vuelta
        self.explorador = None
        self.region_base = None
        self._preparado = False

    # ------------------------------------------------------------------
    def actualizar(self):
        m = self.m
        if not self.j.vivo or m.terminado:
            return
        if (m.tick + self.p * 3) % self.dif["periodo"]:
            return
        self._cache_lugar = {}
        self.ocupados = set()
        self._censo()
        if not self.cgs and not self.trabajadores:
            return
        self.gasto = self._comprometido()
        if not self._preparado:
            self._preparar()
        self._revisar_pedidos()
        self._trabajadores_ociosos()
        self._entrenar_trabajadores()
        self._retomar_obras()
        self._suministro()
        self._construcciones()
        self._produccion()
        if self.dif["investiga"]:
            self._investigar()
        self._militar()
        if self.dif["habilidades"]:
            self._habilidades()

    def cmd(self, **c):
        self.m.comando(self.p, c)

    def _puedo(self, costo):
        """¿Alcanza el dinero, descontando lo ya comprometido en esta actualización?"""
        return (self.j.dinero - self.gasto[0] >= costo[0]
                and self.j.agua - self.gasto[1] >= costo[1])

    def _gastar(self, costo):
        self.gasto[0] += costo[0]
        self.gasto[1] += costo[1]

    def _comprometido(self):
        """Lo que cuestan las obras encargadas que aún no empiezan. El mundo cobra la obra cuando
        el trabajador llega al sitio: si ese dinero se gastara mientras camina, al llegar faltaría
        y la obra no empezaría nunca (así la IA no pasaba de la central de telégrafos)."""
        stats = self.j.stats
        dinero = agua = 0
        for u in self.unidades:
            o = u.orden
            if o is not None and o.tipo == CONSTRUIR and u.fase == 0 and o.dato in stats:
                costo = stats[o.dato].costo
                dinero += costo[0]
                agua += costo[1]
        return [dinero, agua]

    # ------------------------------------------------------------------
    def _censo(self):
        m = self.m
        p = self.p
        self.unidades = [u for u in m.unidades.values() if u.dueno == p and u.vivo]
        self.edificios = [b for b in m.edificios.values() if b.dueno == p and b.vivo]
        self.por_tipo = {}
        for e in self.unidades + self.edificios:
            self.por_tipo.setdefault(e.tipo.id, []).append(e)
        self.trabajadores = self.por_tipo.get("trabajador", [])
        self.cgs = [b for b in self.por_tipo.get("cuartel_general", []) if b.construido]
        self.ejercito = [u for u in self.unidades
                         if not u.tipo.trabajador and u.capa == TIERRA and not u.dentro
                         and (u.tipo.arma is not None or u.tipo.curar_ritmo)]
        self.en_cola = {}
        for b in self.edificios:
            for item in b.cola:
                self.en_cola[item[1]] = self.en_cola.get(item[1], 0) + 1
        self.obras = [b for b in self.edificios if not b.construido]

    def _contar(self, tid):
        return len(self.por_tipo.get(tid, [])) + self.en_cola.get(tid, 0) + sum(
            1 for u in self.trabajadores if u.orden is not None and u.orden.tipo == CONSTRUIR
            and u.fase == 0 and u.orden.dato == tid)

    def _preparar(self):
        m = self.m
        self._preparado = True
        base = self.cgs[0] if self.cgs else self.edificios[0]
        self.base = (base.x, base.y)
        mp = m.mapa
        i = mp.pasable_cercana(TIERRA, base.tx + base.w // 2, base.ty + base.h, 4)
        self.region_base = mp.region[TIERRA][i] if i is not None else None
        # zonas de extracción que no se deben tapar con edificios
        for cg in self.cgs:
            self.zonas_mineras.append(self._zona_minera(cg))
        # punto de reunión: entre la base y el centro del mapa
        cx, cy = m.mapa.ancho_sub // 2, m.mapa.alto_sub // 2
        rx = base.x + (cx - base.x) * 18 // 100
        ry = base.y + (cy - base.y) * 18 // 100
        i = m.mapa.pasable_cercana(TIERRA, rx // TILE, ry // TILE, 10)
        self.reunion = m.mapa.centro_idx(i) if i is not None else (base.x, base.y)
        # cuánto del terreno pisable es de calor: sin pampa ni salar no hacen falta carretas de agua
        pis = mp.base_tierra
        calor = sum(1 for i, c in enumerate(m.calor) if c and pis[i])
        self.calor_mapa = calor * 100 // max(1, sum(pis))

    def _zona_minera(self, cg):
        x0, y0 = cg.tx, cg.ty
        x1, y1 = cg.tx + cg.w, cg.ty + cg.h
        for r in self.m.recursos.values():
            if abs(r.x - cg.x) <= 12 * TILE and abs(r.y - cg.y) <= 12 * TILE:
                x0 = min(x0, r.tx)
                y0 = min(y0, r.ty)
                x1 = max(x1, r.tx + r.w)
                y1 = max(y1, r.ty + r.h)
        return (x0 - 1, y0 - 1, x1 + 1, y1 + 1)

    # ------------------------------------------------------------------
    # Economía
    def _trabajadores_ociosos(self):
        molinos = [b for b in self.por_tipo.get("molino_agua", []) if b.construido]
        en_agua = {}
        en_salitre = {}
        for u in self.trabajadores:
            o = u.orden
            if o is not None and o.tipo == RECOLECTAR:
                if o.dato == "agua":
                    en_agua[o.obj] = en_agua.get(o.obj, 0) + 1
                else:
                    en_salitre[o.obj] = en_salitre.get(o.obj, 0) + 1
        cupo = self.dif["agua"]
        if self.j.agua > 900 and self.j.dinero < 400:
            cupo = 1
            # sobra agua: los aguateros de más vuelven al salitre
            for mol in molinos:
                sobran = en_agua.get(mol.pozo, 0) - cupo
                for u in self.trabajadores:
                    if sobran <= 0:
                        break
                    o = u.orden
                    if o is not None and o.tipo == RECOLECTAR and o.dato == "agua" and o.obj == mol.pozo \
                            and not u.dentro and not u.carga:
                        r = self._salitre_para(u, en_salitre)
                        if r is not None:
                            self.cmd(c="recolectar", u=[u.id], t=r.id)
                            en_salitre[r.id] = en_salitre.get(r.id, 0) + 1
                            sobran -= 1
                en_agua[mol.pozo] = cupo
        for u in self.trabajadores:
            if u.orden is not None or u.dentro:
                continue
            asignado = False
            for mol in molinos:
                if en_agua.get(mol.pozo, 0) < cupo:
                    self.cmd(c="recolectar", u=[u.id], t=mol.pozo)
                    en_agua[mol.pozo] = en_agua.get(mol.pozo, 0) + 1
                    asignado = True
                    break
            if asignado:
                continue
            r = self._salitre_para(u, en_salitre)
            if r is not None:
                self.cmd(c="recolectar", u=[u.id], t=r.id)
                en_salitre[r.id] = en_salitre.get(r.id, 0) + 1

    def _salitre_para(self, u, asignados):
        mejor = None
        mejor_k = None
        for r in self.m.recursos.values():
            if r.rtipo != "salitre" or not r.vivo or r.cantidad <= 0:
                continue
            cerca_cg = any(abs(r.x - cg.x) <= 12 * TILE and abs(r.y - cg.y) <= 12 * TILE for cg in self.cgs)
            if not cerca_cg:
                continue
            d = (r.x - u.x) ** 2 + (r.y - u.y) ** 2
            k = (asignados.get(r.id, 0), d, r.id)
            if mejor_k is None or k < mejor_k:
                mejor, mejor_k = r, k
        return mejor

    def _entrenar_trabajadores(self):
        objetivo = self.dif["trabajadores"] * max(1, len(self.cgs))
        objetivo = min(objetivo, 60)
        actuales = len(self.trabajadores) + self.en_cola.get("trabajador", 0)
        if actuales >= objetivo:
            return
        costo = self.j.stats["trabajador"].costo
        for cg in self.cgs:
            if len(cg.cola) < 2 and self._puedo(costo):
                self.cmd(c="entrenar", e=[cg.id], t="trabajador")
                self._gastar(costo)
                actuales += 1
                if actuales >= objetivo:
                    return

    def _retomar_obras(self):
        """Manda a terminar, con el comando reparar, cada obra propia a medio levantar que nadie levanta
        (su trabajador murió o se fue), antes de pedir obras nuevas: si no, la obra abandonada ocupaba
        para siempre su cupo de obras, y a Fácil, que hace una por vez, le frenaba todo el plan. Seguirla
        no cuesta nada: se pagó al empezarla. Con el enemigo armado a la vista junto a la obra, espera a
        que se vaya: el trabajador caería también."""
        if not self.obras:
            return
        m = self.m
        levantadas = {u.orden.obj for u in self.unidades
                      if u.orden is not None and u.orden.tipo in (CONSTRUIR, REPARAR) and u.orden.obj}
        for b in self.obras:
            # el hospital de sangre lo monta su ambulancia: un trabajador no lo puede levantar
            if b.id in levantadas or b.tipo.desmonta_en:
                continue
            if any(e.tipo.arma is not None and not (e.oculta and not m.detectado(self.p, e))
                   for e in self._enemigos_cerca(b, 10 * TILE)):
                continue
            u = self._constructor(b.x, b.y)
            if u is None:
                return
            self.cmd(c="reparar", u=[u.id], t=b.id)
            self.ocupados.add(u.id)

    def _suministro(self):
        j = self.j
        if j.pob_max >= self.m.cat.poblacion_maxima:
            return
        productores = sum(1 for b in self.edificios if b.construido and b.tipo.produce)
        margen = 3 + 2 * productores
        en_obra = sum(1 for b in self.obras if b.tipo.poblacion) + sum(
            1 for u in self.trabajadores if u.orden is not None and u.orden.tipo == CONSTRUIR
            and u.fase == 0 and self.m.cat.edificios[u.orden.dato].poblacion)
        if j.pob_usada + margen >= j.pob_max + en_obra * 10 and en_obra < 1 + productores // 4:
            self._construir("deposito")

    def _construcciones(self):
        j = self.j
        en_curso = len(self.obras) + sum(1 for u in self.trabajadores if u.orden is not None
                                         and u.orden.tipo == CONSTRUIR and u.fase == 0)
        if en_curso >= self.dif["obras"]:
            return
        self.reserva = (0, 0)
        self.reserva_pieza = False
        n_trab = len(self.trabajadores)
        if self.naval is not None and self._contar("muelle") < 1 and j.tiene("maestranza"):
            costo = j.stats["muelle"].costo
            if not self._puedo(costo):
                self.reserva = costo
                return
            if self._construir("muelle"):
                return
        for tid, minimo, cantidad, rebajada in self.plan:
            if tid not in j.faccion.edificios or n_trab < minimo:
                continue
            if tid == "barracas" and cantidad > self.dif["barracas"]:
                continue
            if self._contar(tid) >= cantidad:
                continue
            if rebajada and self._contar("barracas") < self.dif["barracas"] + 1:
                # lo que solo alcanza con el mínimo rebajado espera a la barraca de más (la de abajo,
                # con más de 700 $ en caja): Fácil abre como antes y después sigue hasta el parque
                break
            tipo = self.m.cat.edificios[tid]
            if not j.requisitos(tipo):
                continue
            tipo_e = self.m.cat.edificios[tid]
            if self._lugar(tipo_e) is None:
                continue
            costo = j.stats[tid].costo
            if not self._puedo(costo):
                # se ahorra para la próxima obra del plan
                self.reserva = costo
                return
            self._construir(tid)
            return
        # expansión
        if self.dif["expandir"] and len(self.cgs) < 3 and self._contar("cuartel_general") <= len(self.cgs):
            minutos = self.m.tick / (TICKS * 60)
            if (minutos > 7 and len(self.cgs) == 1) or (minutos > 14 and len(self.cgs) == 2) \
                    or self._salitre_cerca() < 1500:
                if self._expandir():
                    return
        # más barracas si sobra salitre
        if j.dinero > 700 and self._contar("barracas") < self.dif["barracas"] + 1:
            self._construir("barracas")
        if "fortin" in j.faccion.edificios and self._contar("fortin") < 2 and n_trab >= 14:
            self._construir("fortin")

    def _salitre_cerca(self):
        total = 0
        for r in self.m.recursos.values():
            if r.rtipo == "salitre" and any(abs(r.x - cg.x) <= 12 * TILE and abs(r.y - cg.y) <= 12 * TILE
                                            for cg in self.cgs):
                total += r.cantidad
        return total

    def _constructor(self, x, y):
        """El trabajador libre más cercano a (x, y). No toma a los que ya recibieron una obra en esta
        vuelta: su orden llega al mundo en el próximo tick, y una segunda la pisaría (un reparar sobre
        la orden de una obra pedida haría que _revisar_pedidos vetara un buen lugar)."""
        mejor = None
        mejor_k = None
        for u in self.trabajadores:
            if u.dentro or u.id in self.ocupados:
                continue
            o = u.orden
            if o is not None and o.tipo in (CONSTRUIR, REPARAR):
                continue
            if o is not None and o.tipo == RECOLECTAR and (u.carga or u.fase == 2):
                continue
            k = ((u.x - x) ** 2 + (u.y - y) ** 2, u.id)
            if mejor_k is None or k < mejor_k:
                mejor, mejor_k = u, k
        return mejor

    def _construir(self, tid):
        j = self.j
        tipo = self.m.cat.edificios[tid]
        if not self._puedo(j.stats[tid].costo) or not j.requisitos(tipo):
            return False
        lugar = self._lugar(tipo)
        if lugar is None:
            return False
        tx, ty = lugar
        u = self._constructor(tx * TILE, ty * TILE)
        if u is None:
            return False
        self.cmd(c="construir", u=[u.id], e=tid, tx=tx, ty=ty)
        self._gastar(j.stats[tid].costo)
        self._cache_lugar = {}
        self.pedidos[u.id] = (tid, tx, ty, self.m.tick)
        self.ocupados.add(u.id)
        return True

    def _revisar_pedidos(self):
        """Veta los lugares donde una obra no se pudo empezar (inalcanzables u ocupados)."""
        m = self.m
        for uid, (tid, tx, ty, t0) in list(self.pedidos.items()):
            if m.tick - t0 < 4:
                continue
            u = m.entidad(uid)
            o = u.orden if u is not None else None
            sigue = o is not None and o.tipo == CONSTRUIR and o.dato == tid and o.x == tx and o.y == ty
            if sigue and u.fase == 0 and m.tick - t0 > TICKS * 60:
                self.vetados.add((tid, tx, ty))
                self.cmd(c="detener", u=[uid])
                del self.pedidos[uid]
            elif not sigue or u.fase >= 1:
                levantado = any(b.tipo.id == tid and b.tx == tx and b.ty == ty for b in self.edificios)
                # si no alcanzó el dinero, el lugar sirve: se vuelve a intentar ahí
                if not levantado and not sigue and self.j.puede_pagar(self.j.stats[tid].costo):
                    self.vetados.add((tid, tx, ty))
                del self.pedidos[uid]

    def _lugar(self, tipo):
        if tipo.id in self._cache_lugar:
            return self._cache_lugar[tipo.id]
        r = self._buscar_lugar(tipo)
        self._cache_lugar[tipo.id] = r
        return r

    def _buscar_lugar(self, tipo):
        m = self.m
        if tipo.sobre_recurso:
            mejor = None
            mejor_d = None
            for r in m.recursos.values():
                if r.rtipo != "agua" or (r.molino and m.entidad(r.molino) is not None):
                    continue
                if any(u.orden is not None and u.orden.tipo == CONSTRUIR and u.orden.x == r.tx
                       and u.orden.y == r.ty for u in self.trabajadores):
                    continue
                d = min(((r.x - cg.x) ** 2 + (r.y - cg.y) ** 2 for cg in self.cgs), default=None)
                if d is None or d > (16 * TILE) ** 2:
                    continue
                if m.validar_lugar(self.p, tipo, r.tx, r.ty) is None and (mejor_d is None or d < mejor_d):
                    mejor, mejor_d = (r.tx, r.ty), d
            return mejor
        if tipo.costero:
            return self._lugar_costero(tipo)
        cg = self.cgs[0] if self.cgs else self.edificios[0]
        cx, cy = cg.tx + cg.w // 2, cg.ty + cg.h // 2
        giro = self.azar.entero(4)
        for r in range(3, 22):
            cand = []
            for dy in range(-r, r + 1):
                for dx in (-r, r) if abs(dy) != r else range(-r, r + 1):
                    cand.append((cx + dx - tipo.ancho // 2, cy + dy - tipo.alto // 2))
            k = len(cand)
            inicio = (giro * k) // 4
            for i in range(k):
                tx, ty = cand[(inicio + i) % k]
                if self._apto(tipo, tx, ty) and m.validar_lugar(self.p, tipo, tx, ty) is None:
                    return tx, ty
        return None

    def _apto(self, tipo, tx, ty):
        m = self.m
        mp = m.mapa
        if (tipo.id, tx, ty) in self.vetados:
            return False
        if mp.dentro(tx, ty) and self.region_base is not None:
            if mp.region[TIERRA][ty * mp.w + tx] != self.region_base:
                return False
        x0, y0, x1, y1 = tx - 1, ty - 1, tx + tipo.ancho + 1, ty + tipo.alto + 1
        for zx0, zy0, zx1, zy1 in self.zonas_mineras:
            if x0 < zx1 and x1 > zx0 and y0 < zy1 and y1 > zy0:
                return False
        mp = m.mapa
        for y in range(y0, y1):
            for x in range(x0, x1):
                if not mp.dentro(x, y):
                    return False
                if mp.ocupado[y * mp.w + x]:
                    return False
        for u in self.trabajadores:
            o = u.orden
            if o is not None and o.tipo == CONSTRUIR and u.fase == 0:
                ot = m.cat.edificios.get(o.dato)
                if ot and x0 < o.x + ot.ancho + 1 and x1 > o.x - 1 and y0 < o.y + ot.alto + 1 and y1 > o.y - 1:
                    return False
        return True

    def _lugar_costero(self, tipo):
        m = self.m
        mp = m.mapa
        cg = self.cgs[0] if self.cgs else self.edificios[0]
        cx, cy = cg.tx, cg.ty
        for r in range(3, 30):
            for dy in range(-r, r + 1):
                for dx in (-r, r) if abs(dy) != r else range(-r, r + 1):
                    tx, ty = cx + dx, cy + dy
                    if not mp.dentro(tx, ty):
                        continue
                    if self._apto(tipo, tx, ty) and m.validar_lugar(self.p, tipo, tx, ty) is None:
                        return tx, ty
        return None

    def _expandir(self):
        m = self.m
        tipo = m.cat.edificios["cuartel_general"]
        if not self._puedo(self.j.stats["cuartel_general"].costo):
            return False
        base_reg = m.mapa.region[TIERRA][m.mapa.idx_de(*self.base)]
        grupos = []
        for r in m.recursos.values():
            if r.rtipo != "salitre" or r.cantidad <= 0:
                continue
            if any(abs(r.x - b.x) <= 14 * TILE and abs(r.y - b.y) <= 14 * TILE for b in self.edificios):
                continue
            if any(abs(r.x - b.x) <= 14 * TILE and abs(r.y - b.y) <= 14 * TILE
                   for b in m.edificios.values() if b.dueno != self.p):
                continue
            if m.mapa.region[TIERRA][m.mapa.idx_de(r.x, r.y + TILE)] != base_reg and \
                    m.mapa.pasable_cercana(TIERRA, r.tx, r.ty + 1, 3, base_reg) is None:
                continue
            grupos.append(r)
        if not grupos:
            return False
        bx, by = self.base
        r0 = min(grupos, key=lambda r: ((r.x - bx) ** 2 + (r.y - by) ** 2, r.id))
        expl = m.explorado[m.equipo_de(self.p)]
        if not expl[m.mapa.idx_de(r0.x, r0.y)] or not expl[m.mapa.idx_de(r0.x, r0.y + 4 * TILE)]:
            # primero hay que reconocer el terreno: va un trabajador
            if self.explorador is None or m.entidad(self.explorador) is None:
                u = self._constructor(r0.x, r0.y)
                if u is not None:
                    self.explorador = u.id
                    self.cmd(c="mover", u=[u.id], x=r0.x // 16, y=(r0.y + 3 * TILE) // 16)
            return True
        # busca un lugar a la distancia mínima de los yacimientos, cerca del grupo
        mejor = None
        mejor_d = None
        for ty in range(r0.ty - 9, r0.ty + 10):
            for tx in range(r0.tx - 9, r0.tx + 10):
                if m.validar_lugar(self.p, tipo, tx, ty) is not None:
                    continue
                d = (tx + 2 - r0.tx) ** 2 + (ty + 1 - r0.ty) ** 2
                if mejor_d is None or d < mejor_d:
                    mejor, mejor_d = (tx, ty), d
        if mejor is None:
            return False
        u = m.entidad(self.explorador) if self.explorador else None
        if u is None:
            u = self._constructor(mejor[0] * TILE, mejor[1] * TILE)
        if u is not None:
            self.cmd(c="construir", u=[u.id], e="cuartel_general", tx=mejor[0], ty=mejor[1])
            self._gastar(self.j.stats["cuartel_general"].costo)
            self.pedidos[u.id] = ("cuartel_general", mejor[0], mejor[1], m.tick)
            self.ocupados.add(u.id)
            self.explorador = None
            return True
        return False

    # ------------------------------------------------------------------
    # Producción
    def _produccion(self):
        j = self.j
        fac = j.faccion
        if self.reserva_pieza:
            # lo ahorrado para la pieza en la vuelta anterior: se decide de nuevo ahora
            self.reserva = (0, 0)
            self.reserva_pieza = False
        # orden de compra: la primera pieza, un héroe, el resto de la batería y los demás héroes
        en_tierra = any(self.m.cat.unidades[h].capa == TIERRA for h in j.heroes)
        piezas = sum(self._contar(tid) for tid, _peso in MEZCLA_PIEZAS)
        if self.reserva == (0, 0) and j.tiene("estado_mayor") and \
                (self._pieza_que_falta() is None or (piezas and not en_tierra)):
            for h in fac.heroes:
                if self.m.cat.unidades[h].capa == TIERRA and h not in j.heroes:
                    self.reserva = j.stats[h].costo
                    break
        inf = len(self.por_tipo.get("infante", [])) + self.en_cola.get("infante", 0)
        planifica = j.dinero < 150 and len(self.obras) == 0 and self._contar("barracas") == 0
        if planifica:
            return
        # la artillería va primero: si no alcanza, se ahorra para la pieza y las barracas no se
        # llevan ese dinero (formar infantería es más barato y, si no, siempre ganaba)
        pieza = self._pieza_deseada()
        if pieza is not None and not self._formar_pieza(pieza) and self.reserva == (0, 0) \
                and j.pob_usada + self.m.cat.unidades[pieza].poblacion <= j.pob_max:
            self.reserva = j.stats[pieza].costo
            self.reserva_pieza = True
        for b in self.edificios:
            if not b.construido or len(b.cola) >= 2 or b.sabotaje_hasta > self.m.tick:
                continue
            tid = None
            t = b.tipo.id
            if t == "barracas":
                tid = self._eleccion_barracas(inf)
            elif t == "caballeriza":
                opciones = [u for u in ("granadero", "cazador") if u in fac.unidades]
                if "baqueano" in fac.unidades and self._contar("baqueano") < 2:
                    opciones = ["baqueano"]
                tid = opciones[self.azar.entero(len(opciones))] if opciones else None
            elif t == "estado_mayor":
                for h in fac.heroes:
                    ht = self.m.cat.unidades[h]
                    if ht.capa == TIERRA and h not in j.heroes:
                        tid = h
                        if self.reserva == j.stats[h].costo and not self.reserva_pieza:
                            self.reserva = (0, 0)
                        break
                if tid is None and self._contar("espia") < 1:
                    tid = "espia"
            elif t == "muelle" and self.naval is not None:
                if self._contar("transporte") < 3:
                    tid = "transporte"
            elif t == "hospital_campana":
                # ambulancias para montar hospitales de sangre junto a la tropa que ataca
                cuota = self.dif.get("ambulancias", 0)
                if cuota and len(self.ejercito) >= 8 \
                        and self._contar("ambulancia") + self._contar("hospital_sangre") < cuota:
                    tid = "ambulancia"
            elif t == "deposito":
                # carretas de agua para la tropa que marcha y combate en la pampa
                cuota = self.dif.get("carretas", 0)
                if cuota and self.calor_mapa >= 10 and len(self.ejercito) >= 6 \
                        and self._contar("carreta_agua") < cuota:
                    tid = "carreta_agua"
            if tid is None or tid not in fac.unidades:
                continue
            ut = self.m.cat.unidades[tid]
            costo = j.stats[tid].costo
            # lo que no gasta agua (el infante, el montonero) no espera el agua de la reserva: le basta
            # el dinero que sobra después de ella
            reserva = (costo[0] + self.reserva[0], costo[1] + self.reserva[1] if costo[1] else 0)
            if not j.requisitos(ut) or not self._puedo(reserva):
                continue
            if j.pob_usada + ut.poblacion > j.pob_max:
                continue
            self.cmd(c="entrenar", e=[b.id], t=tid)
            self._gastar(costo)
            self.en_cola[tid] = self.en_cola.get(tid, 0) + 1
            if self.reunion and not b.reunion:
                self.cmd(c="reunion", e=[b.id], x=self.reunion[0] // 16, y=self.reunion[1] // 16)

    def _pieza_que_falta(self):
        """La pieza que le falta a la batería (la que más falta según su peso en la mezcla; a igualdad,
        la primera), o None si está completa según la dificultad y la tropa que la acompaña."""
        cupo = self.dif.get("artilleria", 0)
        if not cupo or not self.por_tipo.get("parque_artilleria"):
            return None
        fac = self.j.faccion
        mezcla = [(tid, peso) for tid, peso in MEZCLA_PIEZAS if tid in fac.unidades]
        piezas = {tid: self._contar(tid) for tid, _peso in mezcla}
        tropa = sum(u.tipo.poblacion for u in self.ejercito
                    if u.tipo.arma is not None and u.tipo.categoria != "artilleria")
        if tropa < TROPA_PRIMERA_PIEZA or not mezcla:
            return None
        if sum(piezas.values()) >= min(cupo, 1 + (tropa - TROPA_PRIMERA_PIEZA) // TROPA_POR_PIEZA):
            return None
        k = min(range(len(mezcla)), key=lambda i: (piezas[mezcla[i][0]] * 12 // mezcla[i][1], i))
        return mezcla[k][0]

    def _pieza_deseada(self):
        """La pieza que toca formar ahora, o None si no hay parque libre o la batería está completa."""
        t = self.m.tick
        if not any(b.construido and not b.cola and b.sabotaje_hasta <= t
                   for b in self.por_tipo.get("parque_artilleria", [])):
            return None
        return self._pieza_que_falta()

    def _formar_pieza(self, tid):
        """Encarga la pieza en el parque libre; False si falta dinero o población."""
        j = self.j
        ut = self.m.cat.unidades[tid]
        costo = j.stats[tid].costo
        if not j.requisitos(ut) or j.pob_usada + ut.poblacion > j.pob_max \
                or not self._puedo((costo[0] + self.reserva[0], costo[1] + self.reserva[1])):
            return False
        t = self.m.tick
        b = next(b for b in self.por_tipo["parque_artilleria"]
                 if b.construido and not b.cola and b.sabotaje_hasta <= t)
        self.cmd(c="entrenar", e=[b.id], t=tid)
        self._gastar(costo)
        self.en_cola[tid] = self.en_cola.get(tid, 0) + 1
        if self.reunion and not b.reunion:
            self.cmd(c="reunion", e=[b.id], x=self.reunion[0] // 16, y=self.reunion[1] // 16)
        return True

    def _eleccion_barracas(self, inf):
        """La tropa que toca formar en las barracas. Si pide un agua que no hay (descontada la que se
        guarda en la reserva), un infante: si no, las barracas esperaban paradas el agua de la cantinera
        o del zapador, con el dinero en caja (en Morro de Arica, sin molino, hasta 4 150 $)."""
        tid = self._tropa_de_barracas(inf)
        agua = self.j.stats[tid].costo[1]
        if agua and self.j.agua - self.gasto[1] < agua + self.reserva[1]:
            return "infante"
        return tid

    def _tropa_de_barracas(self, inf):
        j = self.j
        fac = j.faccion
        if "cantinera" in fac.unidades and j.tiene("hospital_campana") \
                and self._contar("cantinera") * 7 < inf:
            return "cantinera"
        if "ingeniero" in fac.unidades and j.tiene("barracon_instruccion") \
                and self._contar("ingeniero") * 9 < inf:
            return "ingeniero"
        for esp, (cada, tope) in ESPECIAL_BARRACAS.items():
            if esp in fac.unidades and j.tiene("barracon_instruccion"):
                if self._contar(esp) * cada < inf and self._contar(esp) < tope:
                    return esp
        return "infante"

    def _investigar(self):
        j = self.j
        if j.dinero < 300 or j.agua < 150:
            return
        cat = self.m.cat
        for mid in INVESTIGACIONES:
            mej = cat.mejoras.get(mid)
            if mej is None or mid in j.mejoras or mid in j.investigando:
                continue
            if mej.previa and mej.previa not in j.mejoras:
                continue
            if any(not j.tiene(r) for r in mej.requisitos):
                continue
            if mej.edificio == "parque_artilleria" and self._pieza_que_falta() is not None:
                continue        # el parque forma primero las piezas: investigar lo tendría parado
            eds = [b for b in self.por_tipo.get(mej.edificio, []) if b.construido and not b.cola]
            reserva = (mej.costo[0] + self.reserva[0], mej.costo[1] + self.reserva[1])
            if not eds or not self._puedo(reserva):
                continue
            self.cmd(c="investigar", e=eds[0].id, m=mid)
            self._gastar(mej.costo)
            return

    # ------------------------------------------------------------------
    # Ejército
    def _amenaza(self):
        m = self.m
        mejor = None
        mejor_n = 0
        for b in self.edificios:
            n = 0
            px = py = 0
            for e in m.rejilla.cerca(b.x, b.y, 12 * TILE):
                if e.vivo and m.enemigos(self.p, e.dueno) and not e.dentro and m.visible(self.p, e.x, e.y) \
                        and not (e.oculta and not m.detectado(self.p, e)):
                    n += 1
                    px += e.x
                    py += e.y
            if n > mejor_n:
                mejor_n = n
                mejor = (px // n, py // n)
        return mejor, mejor_n

    def _blanco_enemigo(self):
        m = self.m
        bx, by = self.base
        mejor = None
        mejor_k = None
        for b in m.edificios.values():
            if not b.vivo or not m.enemigos(self.p, b.dueno):
                continue
            k = ((b.x - bx) ** 2 + (b.y - by) ** 2, b.id)
            if mejor_k is None or k < mejor_k:
                mejor, mejor_k = b, k
        return mejor

    def _cuidar_veteranos(self):
        """Los veteranos muy heridos se repliegan al hospital y no vuelven al frente hasta curarse."""
        m = self.m
        if not any(b.construido for b in self.por_tipo.get("hospital_campana", [])):
            self.convalecientes = set()
            return
        self.convalecientes = {i for i in self.convalecientes
                               if (u := m.entidad(i)) is not None and u.vivo and u.vida * 100 < u.st.vida * 85}
        graves = [u.id for u in self.ejercito
                  if u.grado >= 2 and u.tipo.biologica and u.vida * 100 < u.st.vida * 35
                  and u.id not in self.convalecientes]
        if graves:
            self.cmd(c="replegar", u=graves)
            self.convalecientes.update(graves)
        self.atacando -= self.convalecientes

    def _militar(self):
        m = self.m
        self._cuidar_veteranos()
        self._ambulancias()
        self._carretas()
        if self.dif.get("formaciones"):
            self._formaciones()
        amenaza, n = self._amenaza()
        defensores = [u for u in self.ejercito if u.id not in self.atacando and u.id not in self.convalecientes]
        if amenaza is not None and n > 0:
            ociosos = [u.id for u in defensores
                       if u.orden is None or u.orden.tipo != ATACAR_MOVER]
            if ociosos:
                self.cmd(c="atacar_mover", u=ociosos, x=amenaza[0] // 16, y=amenaza[1] // 16)
            if n >= 6 and self.atacando and self.oleadas <= 1:
                vuelta = [i for i in self.atacando if m.entidad(i) is not None]
                if vuelta:
                    self.cmd(c="atacar_mover", u=vuelta, x=amenaza[0] // 16, y=amenaza[1] // 16)
                self.atacando = set()
            return
        self.atacando = {i for i in self.atacando if m.entidad(i) is not None}
        blanco = self._blanco_enemigo()
        if blanco is None:
            return
        if self.naval is None and self._necesita_barco(blanco):
            self.naval = {"fase": "reunir", "desde": m.tick}
        pob_ejercito = sum(u.tipo.poblacion for u in defensores)
        if self.naval is not None:
            self._operacion_naval(blanco, defensores, pob_ejercito)
            return
        if pob_ejercito >= self.umbral:
            ids = [u.id for u in defensores]
            self.cmd(c="atacar_mover", u=ids, x=blanco.x // 16, y=blanco.y // 16)
            self.atacando.update(ids)
            self.oleadas += 1
            self.umbral = min(120, self.umbral + self.dif["incremento"])
        # las piezas van detrás del frente; quienes ya atacan y quedaron sin orden siguen al próximo blanco
        apoyo = self._artilleria()
        ociosos = [i for i in self.atacando if i not in apoyo
                   and (u := m.entidad(i)) is not None and u.orden is None and not u.objetivo]
        if ociosos:
            self.cmd(c="atacar_mover", u=ociosos, x=blanco.x // 16, y=blanco.y // 16)
        # los que esperan se juntan en el punto de reunión
        sueltos = [u.id for u in defensores if u.orden is None and not u.objetivo and
                   (u.x - self.reunion[0]) ** 2 + (u.y - self.reunion[1]) ** 2 > (6 * TILE) ** 2]
        if sueltos:
            self.cmd(c="mover", u=sueltos, x=self.reunion[0] // 16, y=self.reunion[1] // 16)

    def _ambulancias(self):
        """Las ambulancias siguen a la tropa que ataca y, cuando se traba en combate, montan un
        hospital de sangre detrás del frente; cuando la tropa sigue de largo o vuelve, lo desmontan
        y la alcanzan."""
        m = self.m
        t = m.tick
        carros = self.por_tipo.get("ambulancia", [])
        tiendas = [b for b in self.por_tipo.get("hospital_sangre", []) if b.vivo]
        self.montados = {b.id: self.montados.get(b.id, t) for b in tiendas if b.construido}
        if not carros and not tiendas:
            return
        frente, centro = self._frente()
        # la tropa está combatiendo (no solo marchando): ahí hace falta el hospital
        trabado = centro is not None and \
            sum(1 for u in frente if t - u.disparo_t < TICKS * 3) * 4 >= len(frente)

        def cubre(b, radio=16):
            return centro is not None and (b.x - centro[0]) ** 2 + (b.y - centro[1]) ** 2 <= (radio * TILE) ** 2

        for b in tiendas:
            if not b.construido or b.desmontando or b.pacientes or cubre(b, 24):
                continue
            if t - self.montados.get(b.id, t) < TICKS * 30:
                continue        # recién montado: atiende a los heridos de la refriega
            heridos = any(h.vivo and h.dueno == self.p and (h.x - b.x) ** 2 + (h.y - b.y) ** 2 < (14 * TILE) ** 2
                          for h in m.heridos.values())
            if not heridos and not self._enemigos_cerca(b, 8 * TILE):
                self.cmd(c="habilidad", u=[b.id], h="desmontar_hospital")
        if centro is None:
            # sin ataque en curso: esperan en el punto de reunión
            for u in carros:
                if u.orden is None and (u.x - self.reunion[0]) ** 2 + (u.y - self.reunion[1]) ** 2 > (6 * TILE) ** 2:
                    self.cmd(c="mover", u=[u.id], x=self.reunion[0] // 16, y=self.reunion[1] // 16)
            return
        cubierto = any(cubre(b) for b in tiendas) or any(
            b.construido and cubre(b) for b in self.por_tipo.get("hospital_campana", []))
        # unas nueve casillas detrás del frente, del lado de la base
        px, py = self._detras(centro, 9)
        for u in carros:
            o = u.orden
            if o is not None and o.tipo == CONSTRUIR:
                continue
            if trabado and not cubierto and (u.x - px) ** 2 + (u.y - py) ** 2 <= (6 * TILE) ** 2:
                lugar = self._lugar_cerca(m.cat.edificios["hospital_sangre"], u.x, u.y)
                if lugar is not None:
                    self.cmd(c="construir", u=[u.id], e="hospital_sangre", tx=lugar[0], ty=lugar[1])
                    cubierto = True
                    continue
            if o is None or (o.x - px) ** 2 + (o.y - py) ** 2 > (4 * TILE) ** 2:
                self.cmd(c="mover", u=[u.id], x=px // 16, y=py // 16)

    def _frente(self):
        """La tropa que ataca (en tierra, sin las piezas de artillería que la apoyan desde atrás) y
        su centro; el centro es None si son menos de cuatro."""
        m = self.m
        frente = [u for i in sorted(self.atacando) if (u := m.entidad(i)) is not None
                  and u.vivo and u.capa == TIERRA and not u.dentro and u.tipo.categoria != "artilleria"]
        if len(frente) < 4:
            return frente, None
        return frente, (sum(u.x for u in frente) // len(frente), sum(u.y for u in frente) // len(frente))

    def _artilleria(self):
        """Las piezas que van al ataque marchan detrás de la infantería, cada una a la distancia del
        frente que le deja batir al enemigo por encima de la propia tropa: el cañón de campaña, de
        más alcance, más atrás; la ametralladora, casi en la línea. Mientras bate un blanco no se la
        mueve: la simulación la emplaza al abrir fuego y la engancha al marchar. Devuelve las que
        lleva así (sin frente, las piezas siguen al blanco como el resto)."""
        t = self.m.tick
        _frente, centro = self._frente()
        if centro is None:
            return set()
        apoyo = set()
        for u in self.ejercito:
            if u.tipo.categoria != "artilleria" or u.id not in self.atacando:
                continue
            apoyo.add(u.id)
            if u.objetivo or u.emplazando or t - u.disparo_t < TICKS * 4:
                continue
            px, py = self._detras(centro, max(1, u.st.alcance // TILE - 6))
            o = u.orden
            if (u.x - px) ** 2 + (u.y - py) ** 2 > (3 * TILE) ** 2 and \
                    (o is None or (o.x - px) ** 2 + (o.y - py) ** 2 > (3 * TILE) ** 2):
                self.cmd(c="atacar_mover", u=[u.id], x=px // 16, y=py // 16)
        return apoyo

    def _detras(self, centro, casillas):
        """Un punto 'casillas' detrás de 'centro', del lado de la base."""
        bx, by = self.base
        d = max(1, isqrt((centro[0] - bx) ** 2 + (centro[1] - by) ** 2))
        atras = min(d, casillas * TILE)
        return centro[0] + (bx - centro[0]) * atras // d, centro[1] + (by - centro[1]) * atras // d

    def _carretas(self):
        """Las carretas de agua acompañan a la tropa que ataca, unas tres casillas detrás del
        frente; con la pipa casi vacía vuelven a llenarla al molino o al Cuartel General más
        cercano (y no se van hasta tenerla llena). Sin ataque esperan en el punto de reunión."""
        carretas = [u for u in self.por_tipo.get("carreta_agua", []) if not u.dentro]
        self.llenando &= {u.id for u in carretas}
        if not carretas:
            return
        _frente, centro = self._frente()
        fuentes = [b for b in self.edificios if b.construido and b.tipo.abastece_radio]
        for u in carretas:
            cap = u.tipo.estanque_cap
            o = u.orden
            if fuentes and (u.estanque * 4 < cap or (u.id in self.llenando and u.estanque * 20 < cap * 19)):
                self.llenando.add(u.id)
                f = min(fuentes, key=lambda b: ((b.x - u.x) ** 2 + (b.y - u.y) ** 2, b.id))
                if combate.dist2_a(u.x, u.y, f) > (f.tipo.abastece_radio * 3 // 4) ** 2 and \
                        (o is None or (o.x - f.x) ** 2 + (o.y - f.y) ** 2 > (3 * TILE) ** 2):
                    self.cmd(c="mover", u=[u.id], x=f.x // 16, y=f.y // 16)
                continue
            self.llenando.discard(u.id)
            if centro is not None:
                px, py = self._detras(centro, 3)
            else:
                px, py = self.reunion
                if o is not None:
                    continue
            if (u.x - px) ** 2 + (u.y - py) ** 2 > (3 * TILE) ** 2 and \
                    (o is None or (o.x - px) ** 2 + (o.y - py) ** 2 > (3 * TILE) ** 2):
                self.cmd(c="mover", u=[u.id], x=px // 16, y=py // 16)

    def _formaciones(self):
        """Guerrilla en la marcha, línea en el combate y cuadro si la caballería enemiga que
        carga (granaderos, lanceros) está cerca y a la vista."""
        m = self.m
        t = m.tick
        tropa = [u for u in self.ejercito if u.tipo.forma_filas]
        if not tropa or not m.cat.formaciones:
            return
        jinetes = [e for e in m.unidades.values() if e.vivo and not e.dentro and e.tipo.carga_bonus
                   and m.enemigos(self.p, e.dueno) and m.visible(self.p, e.x, e.y)]
        r2 = (6 * TILE) ** 2
        cambios = {}
        for u in tropa:
            if any((e.x - u.x) ** 2 + (e.y - u.y) ** 2 <= r2 for e in jinetes):
                f = "cuadro"
            elif t - u.disparo_t < TICKS * 3 or u.objetivo:
                f = "linea"
            elif u.moviendo or u.orden is not None:
                f = "guerrilla"
            else:
                f = "ninguna"
            actual = u.formacion.id if u.formacion is not None else "ninguna"
            if f != actual:
                cambios.setdefault(f, []).append(u.id)
        for f, ids in cambios.items():
            self.cmd(c="formacion", u=ids, f=f)

    def _lugar_cerca(self, tipo, x, y):
        """Un lugar libre para la obra cerca del punto (x, y)."""
        m = self.m
        cx, cy = x // TILE - tipo.ancho // 2, y // TILE - tipo.alto // 2
        for r in range(6):
            for dy in range(-r, r + 1):
                for dx in (-r, r) if abs(dy) != r else range(-r, r + 1):
                    if m.validar_lugar(self.p, tipo, cx + dx, cy + dy) is None:
                        return cx + dx, cy + dy
        return None

    def _necesita_barco(self, blanco):
        mp = self.m.mapa
        reg = mp.region[TIERRA]
        mia = reg[mp.idx_de(*self.base)]
        i = mp.pasable_cercana(TIERRA, blanco.tx - 1, blanco.ty - 1, 6)
        return i is not None and reg[i] != mia and mia != 0

    def _operacion_naval(self, blanco, defensores, pob):
        m = self.m
        nav = self.naval
        transportes = [u for u in self.por_tipo.get("transporte", []) if u.vivo]
        muelles = [b for b in self.por_tipo.get("muelle", []) if b.construido]
        if not muelles or not transportes:
            return
        muelle = muelles[0]
        fase = nav["fase"]
        if fase == "reunir":
            if pob < self.umbral:
                return
            nav["fase"] = "embarcar"
            nav["desde"] = m.tick
            fase = "embarcar"
        if fase == "embarcar":
            libres = {t.id: t.tipo.capacidad - m.espacio_usado(t.cargamento) for t in transportes}
            for u in defensores:
                if u.dentro or (u.orden is not None and u.orden.tipo == CARGAR):
                    continue
                for t in transportes:
                    if libres[t.id] >= u.tipo.espacio:
                        libres[t.id] -= u.tipo.espacio
                        self.cmd(c="cargar", u=[u.id], t=t.id)
                        break
            # los transportes esperan frente al muelle
            for t in transportes:
                if t.orden is None and not t.cargamento and (t.x - muelle.x) ** 2 + (t.y - muelle.y) ** 2 > (5 * TILE) ** 2:
                    self.cmd(c="mover", u=[t.id], x=muelle.x // 16, y=(muelle.y + 2 * TILE) // 16)
            llenos = all(libres[t.id] < 1 for t in transportes)
            if llenos or m.tick - nav["desde"] > TICKS * 40:
                nav["fase"] = "navegar"
                nav["desde"] = m.tick
                cargados = [t.id for t in transportes if t.cargamento]
                if cargados:
                    self.cmd(c="descargar", u=cargados, x=blanco.x // 16, y=blanco.y // 16)
                    self.oleadas += 1
                    self.umbral = min(120, self.umbral + self.dif["incremento"])
                else:
                    nav["fase"] = "reunir"
            return
        if fase == "navegar":
            if all(not t.cargamento for t in transportes) or m.tick - nav["desde"] > TICKS * 90:
                desembarcados = [u.id for u in self.ejercito if u.orden is None]
                if desembarcados:
                    self.cmd(c="atacar_mover", u=desembarcados, x=blanco.x // 16, y=blanco.y // 16)
                    self.atacando.update(desembarcados)
                self.cmd(c="mover", u=[t.id for t in transportes], x=muelle.x // 16, y=(muelle.y + 2 * TILE) // 16)
                nav["fase"] = "reunir"

    # ------------------------------------------------------------------
    def _habilidades(self):
        m = self.m
        t = m.tick
        cat = m.cat
        for u in self.unidades:
            if u.dentro or not u.tipo.habilidades:
                continue
            for hid in u.tipo.habilidades:
                h = cat.habilidades[hid]
                if u.cd.get(hid, 0) > t or (h.energia and u.energia < h.energia):
                    continue
                if h.cuerpo_a_cuerpo:
                    if self._a_la_carga(u):
                        self.cmd(c="habilidad", u=[u.id], h=hid)
                elif h.tipo in ("potenciar_area", "potenciar_propio", "curar_area"):
                    enemigos = self._enemigos_cerca(u, 7 * TILE)
                    if h.tipo == "curar_area":
                        heridos = sum(1 for v in m.rejilla.cerca(u.x, u.y, h.radio)
                                      if m.aliados(self.p, v.dueno) and v.vida * 2 < v.st.vida)
                        if heridos >= 3:
                            self.cmd(c="habilidad", u=[u.id], h=hid)
                    elif len(enemigos) >= 4:
                        self.cmd(c="habilidad", u=[u.id], h=hid)
                elif h.tipo == "bombardeo":
                    enemigos = self._enemigos_cerca(u, h.alcance)
                    if len(enemigos) >= 4:
                        cx = sum(e.x for e in enemigos) // len(enemigos)
                        cy = sum(e.y for e in enemigos) // len(enemigos)
                        self.cmd(c="habilidad", u=[u.id], h=hid, x=cx // 16, y=cy // 16)
                elif h.tipo == "golpe":
                    for e in self._enemigos_cerca(u, h.alcance + 2 * TILE):
                        if e.es_unidad and e.capa == AGUA:
                            self.cmd(c="habilidad", u=[u.id], h=hid, t=e.id)
                            break
                elif h.tipo == "mina" and self.j.minas < 10:
                    ang = self.azar.entero(8)
                    dx, dy = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))[ang]
                    x = u.x + dx * 2 * TILE
                    y = u.y + dy * 2 * TILE
                    self.cmd(c="habilidad", u=[u.id], h=hid, x=x // 16, y=y // 16)
                elif h.tipo in ("sabotaje", "demolicion"):
                    for b in m.edificios_cerca(u.x, u.y, 6 * TILE):
                        if m.enemigos(self.p, b.dueno) and m.visible_edificio(self.p, b):
                            self.cmd(c="habilidad", u=[u.id], h=hid, t=b.id)
                            break
        if t - self.ultimo_reconocimiento > TICKS * 45:
            for b in self.por_tipo.get("central_telegrafos", []):
                if b.construido and b.energia >= cat.habilidades["reconocimiento"].energia:
                    blanco = self._blanco_enemigo()
                    if blanco is not None:
                        self.cmd(c="habilidad", u=[b.id], h="reconocimiento", x=blanco.x // 16, y=blanco.y // 16)
                        self.ultimo_reconocimiento = t
                    break

    def _a_la_carga(self, u):
        """¿Lanza «¡Al corvo!»? Los rotos cargan juntos: uno solo que corre bajo el fuego cae antes
        de llegar (en campo llano, seis rotos que cargan barren a siete infantes en línea y cinco
        no). Carga si a 6 casillas hay al menos dos rotos (él incluido) con la habilidad lista y el
        40 % de su vida, con tropa de a pie o piezas enemigas a 5 casillas o menos. Nunca con
        caballería enemiga cerca, que arrollaría a los rotos en la carga."""
        t = self.m.tick
        if u.vida * 10 < u.st.vida * 4:
            return False
        r2 = (6 * TILE) ** 2
        listos = sum(1 for v in self.unidades
                     if v.vivo and not v.dentro and v.tipo is u.tipo and v.vida * 10 >= v.st.vida * 4
                     and all(v.cd.get(h, 0) <= t for h in u.tipo.habilidades)
                     and (v.x - u.x) ** 2 + (v.y - u.y) ** 2 <= r2)
        if listos < 2:
            return False
        cerca = self._enemigos_cerca(u, 5 * TILE)
        if any(e.tipo.clase == "caballeria" for e in cerca):
            return False
        return any(e.capa == TIERRA and e.tipo.clase in ("infanteria", "artilleria") for e in cerca)

    def _enemigos_cerca(self, u, radio):
        m = self.m
        out = []
        for e in m.rejilla.cerca(u.x, u.y, radio):
            if e.vivo and not e.dentro and m.enemigos(self.p, e.dueno) and m.visible(self.p, e.x, e.y):
                dx = e.x - u.x
                dy = e.y - u.y
                if dx * dx + dy * dy <= radio * radio:
                    out.append(e)
        return out


def distancia(a, b):
    return isqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)
