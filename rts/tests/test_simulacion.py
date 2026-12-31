"""Simulación: economía, obras, producción, combate, habilidades y determinismo."""

import utilidades as U
from salitre.sim.constantes import AGUA, TICKS, TILE
from salitre.sim.entidades import ATACAR, SEGUIR

S = TICKS  # un segundo


def _unidad(m, p, tipo, tx, ty):
    u = m.crear_unidad(p, tipo, tx * TILE + TILE // 2, ty * TILE + TILE // 2)
    m.jugadores[p].pob_usada += u.tipo.poblacion
    return u


def test_recoleccion_de_salitre():
    m = U.mundo()
    trab = U.de(m, 0, "trabajador")
    cg = U.de(m, 0, "cuartel_general")[0]
    sal = [r for r in m.recursos.values() if r.rtipo == "salitre"]
    m.comando(0, {"c": "inteligente", "u": [u.id for u in trab], "t": sal[0].id})
    ventas = []
    for _ in range(60 * S):
        m.paso()
        ventas += [ev for _d, ev in m.eventos if ev[0] == "venta"]
    j = m.jugadores[0]
    assert j.est["salitre_recolectado"] >= 200
    # el cuartel general compra el salitre al contado, 1 $ por unidad, y avisa cada venta
    assert j.dinero == 100 + j.est["salitre_recolectado"]
    propias = [ev for ev in ventas if ev[1] == cg.id]
    assert propias and sum(ev[2] for ev in propias) == j.est["salitre_recolectado"]


def test_molino_y_agua():
    m = U.mundo()
    m.comando(0, {"c": "truco", "dinero": 1000})
    U.avanzar(m, 1)
    pozo = [r for r in m.recursos.values() if r.rtipo == "agua"][0]
    w = U.de(m, 0, "trabajador")[0]
    m.comando(0, {"c": "construir", "u": [w.id], "e": "molino_agua", "tx": pozo.tx, "ty": pozo.ty})
    U.avanzar(m, 40 * S)
    mol = U.de(m, 0, "molino_agua")
    assert mol and mol[0].construido
    # el constructor se pone solo a acarrear agua
    U.avanzar(m, 30 * S)
    assert m.jugadores[0].est["agua_recolectada"] > 0


def test_obra_produccion_y_poblacion():
    m = U.mundo()
    m.comando(0, {"c": "truco", "dinero": 3000})
    U.avanzar(m, 1)
    w = U.de(m, 0, "trabajador")[0]
    m.comando(0, {"c": "construir", "u": [w.id], "e": "barracas", "tx": 6, "ty": 14})
    U.avanzar(m, 55 * S)
    bar = U.de(m, 0, "barracas")
    assert bar and bar[0].construido
    j = m.jugadores[0]
    assert j.pob_max == 10 and j.pob_usada == 6
    m.comando(0, {"c": "entrenar", "e": [bar[0].id], "t": "infante", "n": 5})
    U.avanzar(m, 120 * S)
    # solo caben 4 infantes: la población está al máximo
    assert len(U.de(m, 0, "infante")) == 4
    assert j.pob_usada == 10
    assert any(ev[0] == "pob" for _d, ev in m.eventos) or j.aviso_poblacion_t > 0


def test_requisitos_tecnologicos():
    m = U.mundo()
    m.comando(0, {"c": "truco", "dinero": 5000, "agua": 5000})
    U.avanzar(m, 1)
    w = U.de(m, 0, "trabajador")[0]
    m.comando(0, {"c": "construir", "u": [w.id], "e": "caballeriza", "tx": 6, "ty": 14})
    U.avanzar(m, 2)
    errores = [ev for d, ev in m.eventos if d == 0 and ev[0] == "err"]
    assert not U.de(m, 0, "caballeriza")
    assert m.jugadores[0].requisitos(m.cat.edificios["caballeriza"]) is False
    del errores


def test_combate_y_bajas():
    m = U.mundo()
    a = [_unidad(m, 0, "infante", 30, 30 + k) for k in range(5)]
    b = [_unidad(m, 1, "infante", 34, 30 + k) for k in range(2)]
    U.avanzar(m, 20 * S)
    assert all(not u.vivo for u in b)
    assert any(u.vivo for u in a)
    assert m.jugadores[0].est["enemigos_abatidos"] == 2


def test_cantinera_cura():
    m = U.mundo()
    inf = _unidad(m, 0, "infante", 30, 30)
    can = _unidad(m, 0, "cantinera", 31, 30)
    can.energia = can.st.energia_max
    inf.vida = 10
    U.avanzar(m, 10 * S)
    assert inf.vida == inf.st.vida


def test_cantinera_no_va_hacia_el_enemigo():
    m = U.mundo()
    can = _unidad(m, 0, "cantinera", 30, 30)
    enemigo = _unidad(m, 1, "infante", 37, 30)     # a la vista, fuera de su alcance
    m.comando(1, {"c": "mantener", "u": [enemigo.id]})
    U.avanzar(m, 5)                                   # la visión se actualiza cada 4 ticks
    # sola: no avanza y se avisa por qué
    for c in ("atacar", "inteligente"):
        x0 = can.x
        m.comando(0, {"c": c, "u": [can.id], "t": enemigo.id})
        U.avanzar(m, 1)
        assert any(d == 0 and ev[0] == "err" and "cantinera" in ev[1] for d, ev in m.eventos)
        U.avanzar(m, 3 * S)
        assert abs(can.x - x0) < TILE // 4
    # con tropa armada, la acompaña (sigue al infante) en lugar de ir por el enemigo
    inf = _unidad(m, 0, "infante", 30, 32)
    m.comando(0, {"c": "inteligente", "u": [can.id, inf.id], "t": enemigo.id})
    U.avanzar(m, 2)
    assert inf.orden.tipo == ATACAR and inf.orden.obj == enemigo.id
    assert can.orden.tipo == SEGUIR and can.orden.obj == inf.id


def test_aura_de_heroe():
    m = U.mundo()
    h = _unidad(m, 0, "baquedano", 30, 30)
    inf = _unidad(m, 0, "infante", 32, 30)
    lejos = _unidad(m, 0, "infante", 50, 50)
    U.avanzar(m, 9)
    assert inf.mod("danio_pct", m.tick) == 15
    assert lejos.mod("danio_pct", m.tick) == 0
    del h


def test_habilidad_potenciar_y_minas():
    m = U.mundo(facciones=("chile", "peru"))
    h = _unidad(m, 0, "baquedano", 30, 30)
    inf = _unidad(m, 0, "infante", 31, 31)
    U.avanzar(m, 4)
    m.comando(0, {"c": "habilidad", "u": [h.id], "h": "al_asalto"})
    U.avanzar(m, 2)
    assert inf.mod("ataque_vel_pct", m.tick) == 30
    tor = _unidad(m, 1, "torpedista", 40, 40)
    tor.energia = tor.st.energia_max
    U.avanzar(m, 4)
    m.comando(1, {"c": "habilidad", "u": [tor.id], "h": "sembrar_mina", "x": 41 * 32, "y": 40 * 32})
    U.avanzar(m, 3 * S)
    assert len(m.minas) == 1
    victima = _unidad(m, 0, "infante", 44, 40)
    m.comando(0, {"c": "mover", "u": [victima.id], "x": 38 * 32, "y": 40 * 32 + 16})
    U.avanzar(m, 6 * S)
    assert not victima.vivo
    assert len(m.minas) == 0


def test_artilleria_se_emplaza_y_alcance_minimo():
    m = U.mundo()
    c = _unidad(m, 0, "canon_campana", 20, 20)
    obj = _unidad(m, 1, "infante", 29, 20)
    cerca = _unidad(m, 1, "infante", 21, 21)
    cerca.vida = 10 ** 6
    U.avanzar(m, 4)   # la visión se recalcula cada 4 ticks
    m.comando(0, {"c": "atacar", "u": [c.id], "t": obj.id})
    U.avanzar(m, 2 * S + 4)
    assert c.emplazada
    U.avanzar(m, 6 * S)
    assert not obj.vivo
    # el infante pegado al cañón está dentro del alcance mínimo: no lo puede batir
    m.comando(0, {"c": "atacar", "u": [c.id], "t": cerca.id})
    U.avanzar(m, 3 * S)
    assert cerca.vida >= 10 ** 6      # (puede ganar vida al ascender: pelea contra el cañón)


def test_ventaja_de_altura():
    def tiros_fallidos(altura):
        def extra(d):
            d["altura"] = ["0" * 64 if y < 32 else "1" * 64 for y in range(64)]
        m = U.mundo(U.mapa_llano(extra=extra), facciones=("chile", "bolivia"))
        a = _unidad(m, 0, "infante", 30, 30)    # abajo
        b = _unidad(m, 1, "colorado", 30, 33 if altura else 31)
        b.vida = 10 ** 6
        a.vida = 10 ** 6
        # desde abajo no se ve la meseta: un espía en lo alto da la visión
        _unidad(m, 0, "espia", 33, 36)
        fallos = 0
        for _ in range(40 * S):
            m.paso()
            fallos += sum(1 for _d, ev in m.eventos if ev[0] == "dis" and ev[1] == a.id and ev[4])
        return fallos
    assert tiros_fallidos(False) == 0
    assert tiros_fallidos(True) > 5


def test_transporte_embarca_y_desembarca():
    m = U.mundo(U.mapa_llano(agua_filas=20))
    barco = _unidad(m, 0, "transporte", 30, 46)
    assert barco.capa == AGUA
    tropa = [_unidad(m, 0, "infante", 30 + k, 42) for k in range(3)]
    m.comando(0, {"c": "inteligente", "u": [u.id for u in tropa], "t": barco.id})
    U.avanzar(m, 10 * S)
    assert all(u.dentro == barco.id for u in tropa)
    m.comando(0, {"c": "descargar", "u": [barco.id], "x": 10 * 32, "y": 42 * 32})
    U.avanzar(m, 20 * S)
    assert all(u.dentro == 0 for u in tropa)
    assert all(m.mapa.pasable[0][m.mapa.idx_de(u.x, u.y)] for u in tropa)


def test_trinchera_guarnicion():
    m = U.mundo()
    tr = m.crear_edificio(0, "trinchera", 30, 30, construido=True)
    inf = [_unidad(m, 0, "infante", 28 + k, 34) for k in range(4)]
    m.comando(0, {"c": "inteligente", "u": [u.id for u in inf], "t": tr.id})
    U.avanzar(m, 8 * S)
    assert len(tr.guarnicion) == 4
    enemigo = _unidad(m, 1, "infante", 36, 31)
    U.avanzar(m, 15 * S)
    assert not enemigo.vivo


def test_tiradores_en_el_techo_de_las_barracas_y_del_cuartel():
    m = U.mundo()
    for tipo_id, cap in (("barracas", 6), ("cuartel_general", 8)):
        b = m.crear_edificio(0, tipo_id, 40 if tipo_id == "barracas" else 26, 40, construido=True)
        assert b.tipo.guarnicion == cap and b.tipo.guarnicion_vista == "techo"
    bar = U.de(m, 0, "barracas")[0]
    inf = [_unidad(m, 0, "infante", 38 + k, 46) for k in range(6)]
    m.comando(0, {"c": "inteligente", "u": [u.id for u in inf], "t": bar.id})
    U.avanzar(m, 8 * S)
    assert len(bar.guarnicion) == 6 and all(u.dentro == bar.id for u in inf)
    # un séptimo ya no cabe
    otro = _unidad(m, 0, "infante", 38, 47)
    m.comando(0, {"c": "inteligente", "u": [otro.id], "t": bar.id})
    U.avanzar(m, 6 * S)
    assert not otro.dentro
    # desde el techo alcanzan más lejos que a pie (5 + 2 casillas)
    enemigo = _unidad(m, 1, "infante", 49, 41)
    m.comando(1, {"c": "mantener", "u": [enemigo.id]})
    eventos = []
    for _ in range(12 * S):
        m.paso()
        eventos += [ev for _d, ev in m.eventos if ev[0] == "dis" and len(ev) > 6 and ev[5] == bar.id]
    assert not enemigo.vivo
    assert eventos and all(0 <= ev[6] < 6 for ev in eventos)
    # se puede bajar a uno solo
    m.comando(0, {"c": "descargar", "u": [bar.id], "g": inf[2].id})
    U.avanzar(m, 1)
    assert not inf[2].dentro and len(bar.guarnicion) == 5


def test_heridos_camilleros_y_hospital():
    m = U.mundo(mapa=U.mapa_llano(ancho=200))
    j = m.jugadores[0]
    # sin hospital, la infantería muere en el acto
    a = _unidad(m, 0, "infante", 20, 24)
    m.matar(a, 0, 1)
    U.avanzar(m, 1)
    assert not m.heridos
    hosp = m.crear_edificio(0, "hospital_campana", 14, 20, construido=True)
    U.avanzar(m, 14 * S)
    cam = U.de(m, 0, "camilleros")
    assert len(cam) == 4 and all(c.base_id == hosp.id for c in cam)     # cuatro equipos por hospital
    assert len({c.x // (TILE // 2) for c in cam}) == 4                  # en fila frente a la puerta
    assert j.pob_usada == 6                         # los camilleros no ocupan población
    # caído por fuego de fusil: queda herido; por artillería: muere
    b = _unidad(m, 0, "infante", 24, 24)
    c = _unidad(m, 0, "infante", 25, 25)
    m.matar(b, 0, 1)
    m.matar(c, 0, 1, explosion=True)
    assert len(m.heridos) == 1 and not b.vivo
    infantes_antes = len(U.de(m, 0, "infante"))
    # lo recogen, lo curan (20 s) y vuelve a filas con media vida
    recuperado = None
    for _ in range(50 * S):
        m.paso()
        for _d, ev in m.eventos:
            if ev[0] == "recuperado":
                recuperado = m.ent[ev[2]]
                assert recuperado.vida == recuperado.st.vida // 2
    assert recuperado is not None and recuperado.tipo.id == "infante"
    assert not m.heridos and not hosp.pacientes
    assert len(U.de(m, 0, "infante")) == infantes_antes + 1
    assert j.est["heridos_recuperados"] == 1
    # lejos del hospital también lo van a buscar: va un solo equipo, el libre más cercano
    lejos = _unidad(m, 0, "infante", 60, 60)
    m.matar(lejos, 0, 1)
    U.avanzar(m, 8)
    h = next(iter(m.heridos.values()))
    van = [c for c in cam if c.objetivo == h.id]
    assert len(van) == 1 and h.camillero == van[0].id
    from salitre.red import instantanea as I
    assert I.registro(m, hosp, True, m.tick)[8]["cmc"] == 1          # la ficha: «1 en el campo»
    for _ in range(90 * S):         # unos 30 s de ida, 30 de vuelta y 20 de cura
        m.paso()
        if j.est["heridos_recuperados"] == 2:
            break
    assert j.est["heridos_recuperados"] == 2 and not m.heridos
    # al que no alcanzan a salvar igual lo van a buscar (y se desangra antes de que lleguen)
    U.avanzar(m, 20 * S)
    muy_lejos = _unidad(m, 0, "infante", 185, 20)
    m.matar(muy_lejos, 0, 1)
    U.avanzar(m, 8)
    h = next(iter(m.heridos.values()))
    assert any(c.objetivo == h.id for c in cam)
    U.avanzar(m, 41 * S)
    assert not m.heridos and j.est["heridos_recuperados"] == 2
    # las órdenes del jugador no mueven a los camilleros
    x0 = cam[0].x
    m.comando(0, {"c": "mover", "u": [cam[0].id], "x": 10, "y": 10})
    U.avanzar(m, 3 * S)
    assert abs(cam[0].x - x0) < TILE


def _abatir(m, victima, tirador):
    """El tirador abate a la víctima de un solo golpe (toda su vida restante)."""
    from salitre.sim import combate
    combate.danar(m, victima, victima.vida, tirador.id, tirador.dueno)


def test_veterania_experiencia_y_grados():
    from salitre.red import instantanea as I
    m = U.mundo()
    j0 = m.jugadores[0]
    a = _unidad(m, 0, "infante", 20, 20)
    base = j0.stats["infante"]
    # abatir a un enemigo de su mismo valor: Fogueado (1 galón), con vida, daño y nombre
    _abatir(m, _unidad(m, 1, "infante", 22, 20), a)
    assert a.grado == 1 and a.nombre
    assert a.st.vida == base.vida * 110 // 100 and a.vida == a.st.vida
    assert a.st.danio == (base.danio * 110 + 50) // 100 > base.danio
    assert any(ev[0] == "ascenso" and ev[1] == a.id and ev[2] == 1 for _d, ev in m.eventos)
    # tres enemigos: Veterano (+1 de alcance y de armadura); seis: Aguerrido
    for _ in range(2):
        _abatir(m, _unidad(m, 1, "infante", 22, 20), a)
    assert a.grado == 2
    assert a.st.alcance == base.alcance + TILE and a.st.armadura == base.armadura + 1
    for _ in range(3):
        _abatir(m, _unidad(m, 1, "infante", 22, 20), a)
    assert a.grado == 3 and a.st.vida == base.vida * 130 // 100
    assert j0.est["ascensos"] == 3
    # el grado se ve desde el otro bando (galones, vida máxima y nombre)
    reg = I.registro(m, a, False, m.tick)
    assert reg[8]["v"] == 3 and reg[8]["vm"] == a.st.vida and reg[8]["n"] == a.nombre
    # la experiencia se reparte según el daño, las obras valen la mitad y el fogueo enseña
    b = _unidad(m, 0, "infante", 20, 22)
    c = _unidad(m, 0, "infante", 20, 23)
    v = _unidad(m, 1, "infante", 22, 22)
    from salitre.sim import combate
    combate.danar(m, v, 20, b.id, 0)
    combate.danar(m, v, v.vida, c.id, 0)
    assert b.xp == 20 * 50 * 16 // 45 and c.xp == 25 * 50 * 16 // 45
    assert v.xp == 20 * 50 * 16 * 25 // (100 * 45)       # recibió fuego y siguió en pie
    cg_rival = U.de(m, 1, "cuartel_general")[0]
    d = _unidad(m, 0, "infante", 20, 24)
    combate.danar(m, cg_rival, 100, d.id, 0)
    assert d.xp == 100 * cg_rival.tipo.valor * 16 * 50 // (100 * cg_rival.st.vida)
    # los trabajadores, los héroes y los camilleros no ganan grados
    w = U.de(m, 0, "trabajador")[0]
    _abatir(m, _unidad(m, 1, "infante", 22, 26), w)
    heroe = _unidad(m, 0, "baquedano", 20, 26)
    _abatir(m, _unidad(m, 1, "infante", 22, 26), heroe)
    assert w.xp == 0 and heroe.xp == 0 and not w.grado and not heroe.grado


def test_veterano_herido_conserva_el_grado():
    m = U.mundo(mapa=U.mapa_llano(ancho=200))
    j = m.jugadores[0]
    hosp = m.crear_edificio(0, "hospital_campana", 14, 20, construido=True)
    U.avanzar(m, 10 * S)
    vet = _unidad(m, 0, "infante", 22, 24)
    for _ in range(3):
        _abatir(m, _unidad(m, 1, "infante", 40, 40), vet)
    assert vet.grado == 2
    hoja = (vet.xp, vet.grado, vet.nombre, vet.abatidos)
    recluta = _unidad(m, 0, "infante", 19, 22)          # cae más cerca, pero es recluta
    m.matar(recluta, 0, 1)
    m.matar(vet, 0, 1)
    caido = [h for h in m.heridos.values() if h.hoja]
    assert len(caido) == 1 and caido[0].hoja[1] == 2
    # los camilleros van primero por el veterano
    U.avanzar(m, 4)
    objetivos = {m.ent[c].objetivo for c in hosp.camilleros}
    assert caido[0].id in objetivos
    vuelto = None
    for _ in range(60 * S):
        m.paso()
        for _d, ev in m.eventos:
            if ev[0] == "recuperado" and m.ent[ev[2]].grado:
                vuelto = m.ent[ev[2]]
                vida_al_volver = vuelto.vida
    assert vuelto is not None
    assert (vuelto.xp, vuelto.grado, vuelto.nombre, vuelto.abatidos) == hoja
    assert vuelto.st is j.stats_de("infante", 2) and vida_al_volver == vuelto.st.vida // 2
    assert any(v["nombre"] == hoja[2] and v["grado"] == 2 for v in m.veteranos_de(0))
    # Convalecencia: aguanta 60 s y vuelve con el 75 %; Servicio sanitario: un quinto equipo
    j.aplicar_mejora(m.cat.mejoras["convalecencia"])
    j.aplicar_mejora(m.cat.mejoras["ambulancias"])
    m.refrescar_stats(j)
    U.avanzar(m, 35 * S)
    assert len(hosp.camilleros) == 5
    otro = vuelto
    m.matar(otro, 0, 1)
    h = next(h for h in m.heridos.values() if h.hoja)
    assert h.hasta - m.tick == 60 * S
    vuelto = None
    for _ in range(60 * S):
        m.paso()
        for _d, ev in m.eventos:
            if ev[0] == "recuperado" and m.ent[ev[2]].grado:
                vuelto = m.ent[ev[2]]
                vida_al_volver = vuelto.vida
    assert vuelto is not None and vida_al_volver == vuelto.st.vida * 75 // 100
    # un veterano que se desangra lejos del hospital queda en el libro de los caídos
    lejos = _unidad(m, 0, "granadero", 190, 30)
    _abatir(m, _unidad(m, 1, "infante", 192, 30), lejos)
    assert lejos.grado == 0                    # un infante no basta: el granadero vale más
    _abatir(m, _unidad(m, 1, "granadero", 192, 32), lejos)
    assert lejos.grado == 1
    m.matar(lejos, 0, 1)
    assert any(h.tipo.id == "granadero" for h in m.heridos.values())   # la caballería también cae herida
    U.avanzar(m, 65 * S)
    assert j.est["veteranos_caidos"] == 1
    assert [c["tipo"] for c in m.caidos_de(0)] == ["granadero"]


def _muro(d, x=32, hasta=56):
    """Un muro de roca de norte a sur, con paso solo al fondo del mapa."""
    filas = [list(f) for f in d["terreno"]]
    for y in range(hasta):
        filas[y][x] = "#"
    d["terreno"] = ["".join(f) for f in filas]


def test_camino_por_tramos_rodea_un_muro(monkeypatch):
    """Si la búsqueda agota su presupuesto (hay mucho tráfico o el rodeo es largo), el camino es
    solo un tramo: al terminarlo la unidad pide el siguiente y sigue hasta la meta."""
    from salitre.sim import mundo as mod_mundo
    monkeypatch.setattr(mod_mundo, "PRESUPUESTO_RUTAS", 300)       # cada búsqueda llega a 500 nodos
    m = U.mundo(mapa=U.mapa_llano(64, 64, extra=_muro))
    u = _unidad(m, 0, "infante", 20, 10)
    m.comando(0, {"c": "mover", "u": [u.id], "x": U.px(44 * TILE + TILE // 2), "y": U.px(10 * TILE + TILE // 2)})
    for _ in range(150 * S):
        m.paso()
        if (u.x // TILE, u.y // TILE) == (44, 10):
            break
    assert (u.x // TILE, u.y // TILE) == (44, 10)


def test_camilleros_rodean_el_muro_y_no_abandonan_al_herido(monkeypatch):
    from salitre.sim import mundo as mod_mundo
    monkeypatch.setattr(mod_mundo, "PRESUPUESTO_RUTAS", 300)
    m = U.mundo(mapa=U.mapa_llano(64, 64, extra=_muro))
    j = m.jugadores[0]
    m.crear_edificio(0, "hospital_campana", 14, 20, construido=True)
    U.avanzar(m, 14 * S)
    caido = _unidad(m, 0, "infante", 44, 12)
    m.matar(caido, 0, 1)
    h = next(iter(m.heridos.values()))
    h.hasta = m.tick + 200 * S              # que aguante el rodeo: aquí importa que no lo abandonen
    recogido = False
    for _ in range(190 * S):
        m.paso()
        assert h.camillero >= 0             # nunca se lo da por perdido
        if any(ev[0] == "recogido" and ev[1] == h.id for _d, ev in m.eventos):
            recogido = True
            break
    assert recogido
    for _ in range(150 * S):
        m.paso()
        if j.est["heridos_recuperados"]:
            break
    assert j.est["heridos_recuperados"] == 1


def test_camilleros_de_otra_isla_no_le_quitan_el_herido_a_los_que_pueden_llegar():
    def estrecho(d):
        filas = [list(f) for f in d["terreno"]]
        for f in filas:
            for x in range(30, 34):
                f[x] = "~"
        d["terreno"] = ["".join(f) for f in filas]
    m = U.mundo(mapa=U.mapa_llano(64, 64, extra=estrecho))
    izq = m.crear_edificio(0, "hospital_campana", 10, 20, construido=True)
    der = m.crear_edificio(0, "hospital_campana", 40, 20, construido=True)
    U.avanzar(m, 14 * S)
    caido = _unidad(m, 0, "infante", 28, 24)       # en la isla de la izquierda, junto al estrecho
    m.matar(caido, 0, 1)
    h = next(iter(m.heridos.values()))
    cerca = min((c for c in U.de(m, 0, "camilleros")), key=lambda c: (c.x - h.x) ** 2 + (c.y - h.y) ** 2)
    assert cerca.base_id == der.id                 # en línea recta, el más cercano es de la otra isla
    U.avanzar(m, 8)
    assert m.ent[h.camillero].base_id == izq.id
    assert not any(c.objetivo == h.id for c in U.de(m, 0, "camilleros") if c.base_id == der.id)
    for _ in range(40 * S):
        m.paso()
        if any(ev[0] == "recogido" and ev[1] == h.id for _d, ev in m.eventos):
            break
    assert not h.vivo and h.id not in m.heridos


def test_camilleros_esperan_sin_buscar_camino_si_su_lugar_esta_ocupado():
    m = U.mundo()
    hosp = m.crear_edificio(0, "hospital_campana", 14, 20, construido=True)
    m.crear_edificio(0, "deposito", 13, 23, construido=True)     # tapa la fila de la puerta
    pedidos = []
    original = m.pedir_ruta

    def contar(u, x, y):
        if u.tipo.autonomo:
            pedidos.append(m.tick)
        return original(u, x, y)
    m.pedir_ruta = contar
    U.avanzar(m, 20 * S)
    assert len(hosp.camilleros) == 4
    antes = len(pedidos)
    U.avanzar(m, 10 * S)
    assert len(pedidos) - antes <= 2          # ya están en su lugar (o lo más cerca que se puede)


def test_ambulancia_monta_y_desmonta_el_hospital_de_sangre():
    from salitre.red import instantanea as I
    m = U.mundo(mapa=U.mapa_llano(ancho=200))
    j = m.jugadores[0]
    m.comando(0, {"c": "truco", "revelar": 1})
    hosp = m.crear_edificio(0, "hospital_campana", 14, 20, construido=True)
    U.avanzar(m, 14 * S)
    assert len(hosp.camilleros) == 4
    # el hospital de campaña forma la ambulancia
    j.dinero = j.agua = 1000
    for k in range(2):
        m.crear_edificio(0, "deposito", 20 + k * 3, 14, construido=True)
    assert j.pob_max == 30
    m.comando(0, {"c": "entrenar", "e": [hosp.id], "t": "ambulancia"})
    U.avanzar(m, 31 * S)
    formada = U.de(m, 0, "ambulancia")
    assert len(formada) == 1
    m.matar(formada[0], 0, 1)                   # el carro no cae herido: muere
    U.avanzar(m, 1)
    assert not m.heridos
    amb = _unidad(m, 0, "ambulancia", 100, 30)
    amb.vida = amb.st.vida // 2
    pob = j.pob_usada
    # los trabajadores no levantan el hospital de sangre: solo la ambulancia
    trab = _unidad(m, 0, "trabajador", 98, 34)
    pob += 1
    m.comando(0, {"c": "construir", "u": [trab.id], "e": "hospital_sangre", "tx": 102, "ty": 32})
    U.avanzar(m, 1)
    assert trab.orden is None
    m.comando(0, {"c": "construir", "u": [trab.id, amb.id], "e": "hospital_sangre", "tx": 102, "ty": 32})
    U.avanzar(m, 1)
    assert trab.orden is None and amb.orden is not None
    obra = None
    for _ in range(20 * S):
        m.paso()
        obra = obra or next(iter(U.de(m, 0, "hospital_sangre")), None)
        if obra is not None and obra.construido:
            break
    assert obra is not None and obra.construido and not amb.vivo
    U.avanzar(m, 1)
    assert amb.id not in m.ent and obra.vida == obra.st.vida // 2        # el carro queda en el hospital
    assert j.pob_usada == pob and j.tiene("hospital_sangre")
    U.avanzar(m, 6 * S)
    assert len(obra.camilleros) == 2
    # el que cae junto al hospital de sangre lo recogen sus camilleros y se cura ahí mismo
    caido = _unidad(m, 0, "infante", 106, 36)
    pob += 1
    m.matar(caido, 0, 1)
    pob -= 1
    U.avanzar(m, 8)
    h = next(iter(m.heridos.values()))
    assert m.ent[h.camillero].base_id == obra.id
    for _ in range(15 * S):
        m.paso()
        if obra.pacientes:
            break
    assert len(obra.pacientes) == 1 and not hosp.pacientes
    reg = I.registro(m, obra, True, m.tick)
    assert reg[8]["cm"] == 2 and reg[8]["ce"] == 2 and len(reg[8]["pc"]) == 1
    # desmontar: en 6 s vuelve a ser ambulancia, con el convaleciente en el carro
    m.comando(0, {"c": "habilidad", "u": [obra.id], "h": "desmontar_hospital"})
    U.avanzar(m, 1)
    assert obra.desmontando > 0
    assert I.registro(m, obra, True, m.tick)[7] & I.F_DESMONTA
    U.avanzar(m, 6 * S + 1)
    assert not obra.vivo and not j.tiene("hospital_sangre")
    nueva = U.de(m, 0, "ambulancia")
    assert len(nueva) == 1
    amb = nueva[0]
    assert amb.vida == amb.st.vida // 2 and len(amb.pacientes) == 1
    assert not U.de(m, 0, "camilleros") or all(c.base_id != obra.id for c in U.de(m, 0, "camilleros"))
    assert j.pob_usada == pob
    assert len(I.registro(m, amb, True, m.tick)[8]["pc"]) == 1
    # el convaleciente vuelve a filas junto al carro
    vuelto = None
    for _ in range(25 * S):
        m.paso()
        for _d, ev in m.eventos:
            if ev[0] == "recuperado" and ev[1] == amb.id:
                vuelto = m.ent[ev[2]]
        if vuelto is not None:
            break
    assert vuelto is not None and vuelto.tipo.id == "infante" and not amb.pacientes
    assert (vuelto.x - amb.x) ** 2 + (vuelto.y - amb.y) ** 2 < (3 * TILE) ** 2
    assert j.pob_usada == pob + 1
    # si cae el carro, los veteranos que se curaban en él van al libro de los caídos
    amb.pacientes.append(["infante", 10 * S, (900, 2, 4321, "", 1, 3)])
    assert any(v["nombre"] == 4321 for v in m.veteranos_de(0))
    m.matar(amb, 0, 1)
    U.avanzar(m, 1)
    assert any(c["nombre"] == 4321 for c in m.caidos_de(0))


def test_obra_del_hospital_de_sangre_solo_la_ambulancia():
    m = U.mundo()
    j = m.jugadores[0]
    m.comando(0, {"c": "truco", "revelar": 1})
    U.avanzar(m, 1)
    amb = _unidad(m, 0, "ambulancia", 30, 30)
    trab = _unidad(m, 0, "trabajador", 34, 34)
    m.comando(0, {"c": "construir", "u": [amb.id], "e": "hospital_sangre", "tx": 31, "ty": 32})
    for _ in range(10 * S):
        m.paso()
        if U.de(m, 0, "hospital_sangre"):
            break
    U.avanzar(m, 2 * S)
    obra = U.de(m, 0, "hospital_sangre")[0]
    assert not obra.construido and obra.constructor == amb.id
    # se interrumpe el montaje: el trabajador no puede seguirlo, la ambulancia sí
    m.comando(0, {"c": "detener", "u": [amb.id]})
    m.comando(0, {"c": "inteligente", "u": [trab.id], "t": obra.id, "x": obra.x // 16, "y": obra.y // 16})
    m.comando(0, {"c": "reparar", "u": [trab.id], "t": obra.id})
    U.avanzar(m, 1)
    assert trab.orden is None or trab.orden.obj != obra.id
    avance = obra.progreso
    U.avanzar(m, 2 * S)
    assert obra.progreso == avance
    m.comando(0, {"c": "inteligente", "u": [amb.id], "t": obra.id, "x": obra.x // 16, "y": obra.y // 16})
    eventos = []
    for _ in range(10 * S):
        m.paso()
        eventos += [ev for _d, ev in m.eventos]
        if obra.construido:
            break
    assert obra.construido and not amb.vivo
    assert any(ev[0] == "monta" and ev[1] == amb.id and ev[2] == obra.id for ev in eventos)
    # cancelar la obra de un hospital de sangre no devuelve nada (no costó nada)
    assert j.stats["hospital_sangre"].costo == (0, 0)


def test_instruccion_encuadramiento_y_repliegue():
    m = U.mundo()
    j = m.jugadores[0]
    m.crear_edificio(0, "barracon_instruccion", 14, 20, construido=True)
    j.aplicar_mejora(m.cat.mejoras["ejercicios_tiro"])
    cerca = _unidad(m, 0, "infante", 16, 23)
    lejos = _unidad(m, 0, "infante", 40, 40)
    U.avanzar(m, 55 * S)
    # la instrucción lleva al recluta hasta Fogueado y no más allá
    assert cerca.grado == 1 and lejos.grado == 0 and lejos.xp == 0
    xp = cerca.xp
    U.avanzar(m, 20 * S)
    assert cerca.xp == xp
    # el recluta junto a un Aguerrido de su arma aprende un 50 % más rápido
    sargento = _unidad(m, 0, "infante", 30, 30)
    from salitre.sim import veterania
    veterania.aplicar_hoja(m, sargento, (0, 3, 12345, "", 2, 9))
    recluta = _unidad(m, 0, "infante", 31, 30)
    U.avanzar(m, 8)
    assert recluta.aura.get("experiencia_pct") == 50
    _abatir(m, _unidad(m, 1, "infante", 33, 30), recluta)
    assert recluta.xp == 50 * 16 * 150 // 100
    # repliegue sanitario: sin hospital, aviso; con hospital, los heridos van a curarse
    sargento.vida = 10
    m.comando(0, {"c": "replegar", "u": [sargento.id]})
    U.avanzar(m, 1)
    assert any(ev[0] == "err" for _d, ev in m.eventos)
    hosp = m.crear_edificio(0, "hospital_campana", 20, 34, construido=True)
    m.comando(0, {"c": "replegar", "u": [sargento.id, recluta.id]})
    U.avanzar(m, 1)
    assert sargento.orden is not None and recluta.orden is None     # solo los heridos
    U.avanzar(m, 25 * S)
    assert (sargento.x - hosp.x) ** 2 + (sargento.y - hosp.y) ** 2 < (5 * TILE) ** 2
    assert sargento.vida > 10


def test_veteranos_llegan_con_el_cuartel():
    from salitre.sim.mundo import Mundo
    veteranos = [{"tipo": "infante", "grado": 2, "xp": 160 * 16, "nombre": 777, "ficha": "c1-3",
                  "batallas": 1, "bajas": 4},
                 {"tipo": "granadero", "grado": 1, "xp": 230 * 16, "nombre": 778, "ficha": "c1-4",
                  "batallas": 1, "bajas": 1},
                 {"tipo": "zapador", "grado": 1, "xp": 0, "nombre": 779, "ficha": "c1-5"}]   # no es de Perú
    configs = [{"nombre": "A", "faccion": "chile", "equipo": 0, "posicion": 0, "veteranos": veteranos[:2]},
               {"nombre": "B", "faccion": "peru", "equipo": 1, "posicion": 1, "veteranos": veteranos[2:]}]
    m = Mundo(U.cat(), U.mapa_llano(), configs, semilla=3)
    llegados = [u for u in m.unidades.values() if u.ficha]
    assert sorted((u.tipo.id, u.grado, u.nombre, u.ficha, u.abatidos) for u in llegados) == [
        ("granadero", 1, 778, "c1-4", 1), ("infante", 2, 777, "c1-3", 4)]
    assert all(u.vida == u.st.vida for u in llegados)
    assert m.jugadores[0].pob_usada == 6 + 1 + 5
    # al terminar se informa la hoja de cada veterano vivo
    fichas = {v["ficha"]: v for v in m.veteranos_de(0)}
    assert fichas["c1-3"]["grado"] == 2 and fichas["c1-3"]["bajas"] == 4


def test_el_vencido_se_retira_con_sus_veteranos():
    """El ejército vencido deja el campo: sus veteranos (también los heridos que llevan los
    camilleros o que se curan en el hospital) siguen en filas para la batalla siguiente; los
    heridos que nadie recogió quedan en el campo."""
    from salitre.sim import veterania
    m = U.mundo()
    j1 = m.jugadores[1]
    hosp = m.crear_edificio(1, "hospital_campana", 50, 20, construido=True)
    vet = _unidad(m, 1, "infante", 40, 40)
    veterania.aplicar_hoja(m, vet, (0, 2, 4242, "p1", 1, 5))
    caido = _unidad(m, 1, "infante", 44, 40)
    veterania.aplicar_hoja(m, caido, (0, 1, 4343, "p2", 1, 2))
    m.matar(caido, 0, 0)
    assert any(h.hoja and h.hoja[2] == 4343 for h in m.heridos.values())
    hosp.pacientes.append(["infante", 999, (0, 3, 4444, "p3", 2, 9)])
    perdidas = j1.est["unidades_perdidas"]
    m.comando(1, {"c": "rendirse"})
    U.avanzar(m, 2 * S)
    assert m.terminado and m.ganador == 0
    assert {v["nombre"]: v["estado"] for v in m.veteranos_de(1)} == {4242: "en retirada", 4444: "herido"}
    assert [c["nombre"] for c in m.caidos_de(1)] == [4343]
    assert not any(u.dueno == 1 for u in m.unidades.values())
    assert j1.est["unidades_perdidas"] == perdidas            # retirarse no es morir
    # si el enemigo destruye el hospital, los veteranos que se curaban en él no vuelven
    m2 = U.mundo()
    h2 = m2.crear_edificio(0, "hospital_campana", 14, 20, construido=True)
    h2.pacientes.append(["granadero", 999, (0, 2, 5555, "q1", 1, 3)])
    m2.matar(h2, 0, 1)
    assert [c["nombre"] for c in m2.caidos_de(0)] == [5555] and m2.jugadores[0].est["veteranos_caidos"] == 1


def test_llegada_del_cuartel_en_tren_y_en_carreta():
    from salitre.contenido import mapas
    from salitre.sim.mundo import LLEGADA, Mundo
    for mapa, modo in ((U.mapa_llano(), "carreta"),
                       (mapas.cargar(mapas.listar()["pampa_del_tamarugal"]), "tren")):
        configs = [{"nombre": f"J{i}", "faccion": "chile", "equipo": i, "color": i, "posicion": i}
                   for i in range(2)]
        m = Mundo(U.cat(), mapa, configs, semilla=5, llegada=True)
        assert not m.edificios and not m.unidades
        assert sorted(c.modo for c in m.convoyes.values()) == [modo, modo]
        U.avanzar(m, LLEGADA - 1)
        # mientras vienen en camino nadie pierde por no tener edificios
        assert not m.edificios and all(j.vivo for j in m.jugadores)
        U.avanzar(m, 1)
        assert len(U.de(m, 0, "cuartel_general")) == 1 and len(U.de(m, 1, "cuartel_general")) == 1
        assert len(U.de(m, 0, "trabajador")) == 6
        cg = U.de(m, 0, "cuartel_general")[0]
        assert (cg.tx, cg.ty) == tuple(mapa.inicios[0])
        U.avanzar(m, 12 * S)
        assert not m.convoyes                    # el tren o la carreta se retiraron
        assert m.jugadores[0].est["salitre_recolectado"] > 0


def test_determinismo():
    def correr():
        from salitre.ia.ia import IA
        m = U.mundo(U.mapa_llano(80, 80), semilla=99)
        ias = [IA(m, 0), IA(m, 1)]
        for _ in range(4 * 60 * S):
            for ia in ias:
                ia.actualizar()
            m.paso()
        return m.suma_control(), m.tick
    assert correr() == correr()


def test_repeticion_reproduce_partida():
    from salitre.ia.ia import IA
    m = U.mundo(U.mapa_llano(80, 80), semilla=5, registrar=True)
    ias = [IA(m, 0), IA(m, 1)]
    for _ in range(3 * 60 * S):
        for ia in ias:
            ia.actualizar()
        m.paso()
    registro = list(m.registro)
    m2 = U.mundo(U.mapa_llano(80, 80), semilla=5)
    k = 0
    for _ in range(3 * 60 * S):
        while k < len(registro) and registro[k][0] == m2.tick + 1:
            m2.comando(registro[k][1], registro[k][2])
            k += 1
        m2.paso()
    assert m2.suma_control() == m.suma_control()


# ----------------------------------------------------------------------
# IA: el dinero de las obras encargadas y la batería de artillería

def _base_de_la_ia(infantes=0, dificultad="dificil"):
    """La IA del jugador 0 con sus obras hechas hasta el parque de artillería y su infantería junto
    al cuartel, que no sale al ataque."""
    from salitre.ia.ia import IA
    m = U.mundo(U.mapa_llano(80, 80))
    for tid, tx, ty in (("barracas", 14, 18), ("maestranza", 18, 18), ("caballeriza", 22, 18),
                        ("central_telegrafos", 27, 18), ("parque_artilleria", 31, 18)):
        m.crear_edificio(0, tid, tx, ty, construido=True)
    for k in range(6):
        m.crear_edificio(0, "deposito", 14 + 3 * k, 22, construido=True)
    for k in range(infantes):
        _unidad(m, 0, "infante", 14 + k % 10, 26 + k // 10)
    ia = IA(m, 0, dificultad)
    ia.umbral = 999
    ia._censo()
    ia._preparar()
    return m, ia


def _turno_de_produccion(ia):
    """Una vuelta de la producción de la IA, sin el plan de obras."""
    ia._censo()
    ia.gasto = ia._comprometido()
    ia.reserva = (0, 0)
    ia.reserva_pieza = False
    ia._produccion()


def test_ia_guarda_el_dinero_de_la_obra_mientras_el_trabajador_camina():
    # el mundo cobra la obra cuando el trabajador llega: antes la IA gastaba ese dinero mientras
    # caminaba, al llegar faltaba y la obra no empezaba (así no pasaba de la central de telégrafos)
    from salitre.ia.ia import IA
    m = U.mundo(U.mapa_llano(80, 80))
    ia = IA(m, 0, "dificil")
    j = m.jugadores[0]
    j.dinero = 200
    trab = U.de(m, 0, "trabajador")[0]
    m.comando(0, {"c": "construir", "u": [trab.id], "e": "barracas", "tx": 15, "ty": 13})
    m.paso()
    ia._censo()
    assert ia._comprometido() == list(j.stats["barracas"].costo)
    faltas = []
    for _ in range(30 * S):
        ia.actualizar()
        m.paso()
        faltas += [ev for p, ev in m.eventos if p == 0 and ev[0] == "err" and ev[1].startswith("Falta")]
    assert not faltas
    obra = [b for b in U.de(m, 0, "barracas") if (b.tx, b.ty) == (15, 13)]
    assert obra, "la obra empezó: el dinero estaba guardado"
    assert len(U.de(m, 0, "trabajador")) + ia.en_cola.get("trabajador", 0) > 6   # y el resto sí se gastó


def test_dos_ia_no_se_quedan_sin_dinero_al_llegar_a_la_obra():
    from salitre.ia.ia import IA
    m = U.mundo(U.mapa_llano(80, 80), semilla=99)
    ias = [IA(m, 0, "dificil"), IA(m, 1, "dificil")]
    faltas = []
    for _ in range(4 * 60 * S):
        for ia in ias:
            ia.actualizar()
        m.paso()
        faltas += [ev for _p, ev in m.eventos if ev[0] == "err" and ev[1].startswith("Falta")]
    assert not faltas            # con la IA anterior: 7 y 10 en estos cuatro minutos
    assert not ias[0].vetados and not ias[1].vetados


def test_ia_arma_su_bateria_segun_la_tropa():
    m, ia = _base_de_la_ia(infantes=7)
    assert ia._pieza_que_falta() is None            # con menos de ocho de tropa, ninguna pieza
    _unidad(m, 0, "infante", 24, 28)
    ia._censo()
    assert ia._pieza_que_falta() == "canon_campana"  # la primera, un cañón de campaña
    # cada pieza pide diez de tropa más; la mezcla: dos cañones de campaña por cada
    # ametralladora y cada cañón de montaña
    esperadas = ["gatling", "artilleria_montana", "canon_campana"]
    for k, tid in enumerate(["canon_campana"] + esperadas[:2]):
        _unidad(m, 0, tid, 40 + 2 * k, 30)
        ia._censo()
        assert ia._pieza_que_falta() is None, f"con {k + 1} piezas y {8 + 10 * k} de tropa basta"
        for n in range(10):
            _unidad(m, 0, "infante", 14 + n, 30 + k)
        ia._censo()
        assert ia._pieza_que_falta() == esperadas[k]
    _unidad(m, 0, "canon_campana", 48, 30)
    for n in range(20):
        _unidad(m, 0, "infante", 14 + n % 10, 34 + n // 10)
    ia._censo()
    assert ia._pieza_que_falta() is None                 # Veterano: una batería de cuatro piezas
    # Recluta: una sola pieza, por mucha tropa que tenga
    m, ia = _base_de_la_ia(infantes=60, dificultad="facil")
    assert ia._pieza_que_falta() == "canon_campana"
    _unidad(m, 0, "canon_campana", 40, 30)
    ia._censo()
    assert ia._pieza_que_falta() is None


def test_ia_ahorra_para_la_pieza_y_la_forma_en_el_parque():
    m, ia = _base_de_la_ia(infantes=12)
    j = m.jugadores[0]
    parque = U.de(m, 0, "parque_artilleria")[0]
    barracas = U.de(m, 0, "barracas")[0]
    # sin el dinero del cañón (300 $ y 200 de agua) la IA lo guarda: las barracas no forman nada
    j.dinero, j.agua = 290, 500
    _turno_de_produccion(ia)
    m.paso()
    assert ia.reserva == j.stats["canon_campana"].costo and ia.reserva_pieza
    assert not parque.cola and not barracas.cola
    j.dinero = 360
    _turno_de_produccion(ia)
    m.paso()
    assert [item[1] for item in parque.cola] == ["canon_campana"]
    assert not ia.reserva_pieza


def test_ia_no_ocupa_el_parque_en_investigar_si_le_faltan_piezas():
    m, ia = _base_de_la_ia(infantes=12)
    j = m.jugadores[0]
    j.dinero = j.agua = 99999
    parque = U.de(m, 0, "parque_artilleria")[0]

    def investigar(vueltas=16):
        for _ in range(vueltas):
            ia._censo()
            ia.gasto = [0, 0]
            ia.reserva = (0, 0)
            ia._investigar()
            m.paso()

    investigar()
    assert not parque.cola                  # alza de mira y manivela rápida, después de la pieza
    assert any(b.cola for b in U.de(m, 0, "maestranza"))
    _unidad(m, 0, "canon_campana", 40, 30)  # la batería que le toca (doce de tropa: una pieza)
    investigar()
    assert [item[1] for item in parque.cola] == ["alza_mira"]


def test_ia_lleva_la_artilleria_detras_del_frente():
    from math import isqrt
    from salitre.sim.entidades import ATACAR_MOVER
    m, ia = _base_de_la_ia()
    frente = [_unidad(m, 0, "infante", 50 + k % 4, 50 + k // 4) for k in range(8)]
    piezas = {tid: _unidad(m, 0, tid, 44, 40 + 3 * k)
              for k, tid in enumerate(("canon_campana", "gatling", "artilleria_montana"))}
    ia._censo()
    ia.atacando = {u.id for u in frente} | {u.id for u in piezas.values()}
    ia._militar()
    m.paso()
    cx = sum(u.x for u in frente) // len(frente)
    cy = sum(u.y for u in frente) // len(frente)
    bx, by = ia.base
    lejos_base = isqrt((cx - bx) ** 2 + (cy - by) ** 2)
    for tid, u in piezas.items():
        o = u.orden
        assert o is not None and o.tipo == ATACAR_MOVER, tid
        # cada pieza, detrás del frente (del lado de la base) a su alcance menos seis casillas: con
        # los bonos de Chile, el cañón de campaña a siete, el de montaña a tres y la ametralladora a una
        atras = max(1, u.st.alcance // TILE - 6)
        d = isqrt((o.x - cx) ** 2 + (o.y - cy) ** 2)
        assert abs(d - atras * TILE) <= TILE, (tid, d / TILE, atras)
        assert isqrt((o.x - bx) ** 2 + (o.y - by) ** 2) < lejos_base, tid
    # la infantería sigue al blanco enemigo; las piezas no se adelantan a ella
    blanco = ia._blanco_enemigo()
    for u in frente:
        assert u.orden is not None and abs(u.orden.x - blanco.x) < 8 * TILE


# ----------------------------------------------------------------------
# Sed y carretas de agua, formaciones, dispersión de la artillería y cobertura del terreno

def _de_terreno(caracter, marcas=()):
    """Mapa llano de un solo terreno (',' pampa, ':' salar...) con algunas casillas marcadas
    ((x, y, carácter): rocas, tamarugos)."""
    def extra(d):
        filas = [list(caracter * 64) for _ in range(64)]
        for x, y, c in marcas:
            filas[y][x] = c
        d["terreno"] = ["".join(f) for f in filas]
    return U.mapa_llano(extra=extra)


def test_la_tropa_se_deshidrata_marchando_en_la_pampa():
    from salitre.red import instantanea as I
    from salitre.sim import combate, comportamiento, logistica
    m = U.mundo(_de_terreno(","))
    s = m.cat.sed
    u = _unidad(m, 0, "infante", 20, 20)
    assert u.agua == s.cantimplora and not logistica.deshidratada(u)
    v0 = comportamiento.velocidad(u, m.tick)
    e0 = combate.enfriamiento_unidad(u, m.tick)
    # quieta en la pampa no gasta agua
    U.avanzar(m, 5 * S)
    assert u.agua == s.cantimplora
    # de ida y vuelta por la pampa, sin carreta, molino ni cuartel cerca
    ida = True
    while u.agua > 0 and m.tick < 400 * S:
        if u.orden is None:
            m.comando(0, {"c": "mover", "u": [u.id], "x": (44 if ida else 20) * 32 + 16, "y": 20 * 32 + 16})
            ida = not ida
        m.paso()
    assert u.agua == 0 and logistica.deshidratada(u)
    assert 95 * S <= m.tick <= 125 * S          # unos 100 s de marcha a pleno sol
    # sin agua marcha un 25 % más lento y tarda el doble en volver a disparar
    assert comportamiento.velocidad(u, m.tick) == v0 * 75 // 100
    assert combate.enfriamiento_unidad(u, m.tick) == e0 * 2
    assert m.jugadores[0].avisos.get("sed")      # el ayudante avisa que la tropa no tiene agua
    reg = I.registro(m, u, True, m.tick)
    assert reg[7] & I.F_DESHIDRATADA and reg[8]["ag"] == 0
    # el enemigo también ve a la tropa sedienta, pero no cuánta agua le queda
    reg = I.registro(m, u, False, m.tick)
    assert reg[7] & I.F_DESHIDRATADA and (reg[8] == 0 or "ag" not in reg[8])


def test_golpe_de_calor_en_el_salar_y_alivio_a_la_sombra():
    from salitre.sim.mapa import COB_SOMBRA
    m = U.mundo(_de_terreno(":", [(30, 20, "T")]))      # salar (calor extremo) con un tamarugo
    s = m.cat.sed
    sol = _unidad(m, 0, "infante", 20, 20)
    sombra = _unidad(m, 0, "infante", 31, 20)
    for u in (sol, sombra):
        u.agua = 0
    U.avanzar(m, 10 * S)
    assert sombra.cobertura & COB_SOMBRA and not sol.cobertura & COB_SOMBRA
    # a la sombra del tamarugo la fatiga crece un 70 % más despacio
    assert sombra.fatiga * 100 == sol.fatiga * s.sombra_pct
    assert sol.vida == sol.st.vida
    U.avanzar(m, 40 * S)
    # al sol del salar, pasado el umbral, el golpe de calor le quita vida
    assert sol.vida < sol.st.vida - 10
    assert sombra.vida == sombra.st.vida
    assert m.jugadores[0].avisos.get("calor")
    # con agua la fatiga se repone
    f = sol.fatiga
    sol.agua = s.cantimplora
    U.avanzar(m, 2 * S)
    assert sol.fatiga < f


def test_la_carreta_de_agua_da_de_beber_y_llena_la_pipa_en_el_molino():
    m = U.mundo(_de_terreno(","))
    s = m.cat.sed
    tropa = [_unidad(m, 0, "infante", 30 + k, 30) for k in range(3)]
    for u in tropa:
        u.agua = 0
        u.fatiga = s.golpe_calor
    lejos = _unidad(m, 0, "infante", 50, 50)
    lejos.agua = 0
    carreta = _unidad(m, 0, "carreta_agua", 31, 31)
    cap = carreta.tipo.estanque_cap
    assert carreta.estanque == cap and carreta.tipo.sed is None
    U.avanzar(m, 8 * S)
    # la tropa que rodea la carreta bebe y se le alivia la fatiga; la lejana, no
    assert all(u.agua > 0 for u in tropa)
    assert all(u.fatiga < s.golpe_calor for u in tropa)
    assert lejos.agua == 0
    # lo que perdió la pipa es lo que bebió la tropa (5 puntos por segundo a cada soldado)
    assert cap - carreta.estanque == sum(u.agua for u in tropa)
    assert all(u.agua == 5 * 8 * s.cantimplora // 100 for u in tropa)
    # junto al molino (sobre el pozo del inicio) la carreta vuelve a llenar la pipa
    m.crear_edificio(0, "molino_agua", 12, 8, True)
    carreta.estanque = cap // 4
    m.comando(0, {"c": "mover", "u": [carreta.id], "x": 16 * 32 + 16, "y": 9 * 32 + 16})
    m.paso()
    while carreta.orden is not None and m.tick < 120 * S:
        m.paso()
    assert carreta.orden is None and carreta.estanque < cap
    # 50 puntos por segundo: del cuarto a la pipa llena en medio minuto
    U.avanzar(m, 30 * S)
    assert carreta.estanque == cap
    # al enemigo no le da de beber
    enemigo = _unidad(m, 1, "infante", 17, 9)
    enemigo.agua = 0
    enemigo.vida = 10 ** 6
    m.comando(1, {"c": "mantener", "u": [enemigo.id]})
    U.avanzar(m, 4 * S)
    assert enemigo.agua == 0
    # y la carreta acompaña a la columna: no ataca, sigue a la tropa armada
    m.comando(0, {"c": "atacar", "u": [carreta.id, tropa[0].id], "t": enemigo.id})
    m.paso()
    assert carreta.orden is not None and carreta.orden.tipo == SEGUIR and carreta.orden.obj == tropa[0].id


def test_la_guarnicion_del_cuartel_bebe():
    m = U.mundo(_de_terreno(","))
    s = m.cat.sed
    cg = m.crear_edificio(0, "cuartel_general", 30, 30, construido=True)
    adentro = _unidad(m, 0, "infante", 29, 35)
    lejos = _unidad(m, 0, "infante", 50, 50)
    for u in (adentro, lejos):
        u.agua = 0
    m.comando(0, {"c": "inteligente", "u": [adentro.id], "t": cg.id})
    U.avanzar(m, 8 * S)
    assert adentro.dentro == cg.id
    # guarecida en el cuartel, la tropa llena la cantimplora (10 por segundo); lejos, no
    adentro.agua = 0
    U.avanzar(m, 5 * S)
    assert adentro.agua == s.cantimplora // 2 and lejos.agua == 0


def test_formaciones_cambian_la_marcha_la_cadencia_y_el_danio():
    from salitre.red import instantanea as I
    from salitre.sim import combate, comportamiento
    m = U.mundo()
    cat = m.cat
    inf = _unidad(m, 0, "infante", 20, 20)
    jinete = _unidad(m, 0, "granadero", 22, 22)
    v0 = comportamiento.velocidad(inf, m.tick)
    e0 = combate.enfriamiento_unidad(inf, m.tick)

    def recibe(tipo_ataque):
        return combate.calcular_danio(cat, 40, tipo_ataque, 0, 0, inf, m.tick)

    # sin formación: 40 de fusil y de sable, 30 de granada (75 % contra la infantería)
    assert (recibe("fusil"), recibe("explosivo"), recibe("sable")) == (40, 30, 40)
    # la caballería no forma; la infantería de fusil sí
    m.comando(0, {"c": "formacion", "u": [inf.id, jinete.id], "f": "linea"})
    m.paso()
    assert inf.formacion.id == "linea" and jinete.formacion is None
    assert comportamiento.velocidad(inf, m.tick) == v0 * 90 // 100
    assert combate.enfriamiento_unidad(inf, m.tick) == e0 * 100 // 130
    assert (recibe("fusil"), recibe("explosivo")) == (40, 30 * 115 // 100)
    assert I.registro(m, inf, False, m.tick)[8]["fo"] == cat.formaciones["linea"].codigo
    m.comando(0, {"c": "formacion", "u": [inf.id], "f": "guerrilla"})
    m.paso()
    assert comportamiento.velocidad(inf, m.tick) == v0 * 120 // 100
    assert combate.danio_pct_unidad(inf, m.tick) == -20
    assert (recibe("fusil"), recibe("explosivo"), recibe("sable")) == (40 * 65 // 100, 30 * 65 // 100, 40)
    m.comando(0, {"c": "formacion", "u": [inf.id], "f": "cuadro"})
    m.paso()
    assert comportamiento.velocidad(inf, m.tick) == v0 * 40 // 100
    m.comando(0, {"c": "formacion", "u": [inf.id], "f": "ninguna"})
    m.paso()
    assert inf.formacion is None and comportamiento.velocidad(inf, m.tick) == v0
    # una formación desconocida no cambia nada
    m.comando(0, {"c": "formacion", "u": [inf.id], "f": "tortuga"})
    m.paso()
    assert inf.formacion is None


def test_el_cuadro_rompe_la_carga_de_la_caballeria():
    def primer_sablazo(formacion):
        m = U.mundo()
        g = _unidad(m, 0, "granadero", 20, 20)
        inf = _unidad(m, 1, "infante", 27, 20)
        inf.vida = 10 ** 6
        m.comando(1, {"c": "formacion", "u": [inf.id], "f": formacion})
        m.comando(1, {"c": "mantener", "u": [inf.id]})
        U.avanzar(m, 4)
        m.comando(0, {"c": "atacar", "u": [g.id], "t": inf.id})
        for _ in range(20 * S):
            antes = inf.vida
            m.paso()
            if any(ev[0] == "dis" and ev[1] == g.id for _d, ev in m.eventos):
                return antes - inf.vida
        raise AssertionError("el granadero no llegó a cargar")
    sable = U.cat().unidades["granadero"].arma.danio
    assert primer_sablazo("ninguna") == 2 * sable      # la carga duplica el daño del choque
    assert primer_sablazo("cuadro") == sable           # contra el cuadro, el daño de siempre


def test_dispersion_cep_de_la_artilleria_en_enteros():
    import math
    from salitre.sim import balistica
    from salitre.sim.azar import Azar
    # logaritmo en base 2 en punto fijo y tabla de senos: enteros y fieles a los valores reales
    for k in (1, 2, 3, 1000, 4097, 65535, 65536):
        assert abs(balistica.log2_q16(k) / 65536 - math.log2(k)) < 1e-4
    for a in range(256):
        assert abs(balistica.seno(a) / 16384 - math.sin(a * math.pi / 128)) <= 1 / 16384
        assert balistica.coseno(a) == balistica.seno(a + 64)
    # Box-Muller: la mitad de los disparos cae dentro del CEP y sin sesgo
    az = Azar(11)
    cep = 2000
    n = 4000
    dentro = sx = sy = 0
    for _ in range(n):
        dx, dy = balistica.desvio(az, cep)
        dentro += dx * dx + dy * dy <= cep * cep
        sx += dx
        sy += dy
    assert 0.46 < dentro / n < 0.54
    assert abs(sx / n) < 100 and abs(sy / n) < 100
    assert balistica.desvio(az, 0) == (0, 0)
    # CEP efectivo: crece con la distancia, un 50 % cuesta arriba y se reduce a la mitad con un
    # observador adelantado (espía o baqueano propio cerca del blanco)
    m = U.mundo()
    canon = _unidad(m, 0, "canon_campana", 20, 20)
    arma = canon.tipo.arma
    base = balistica.cep_efectivo(m, canon, arma, 10 * TILE, 0, 0, False, False)
    assert base == arma.cep * 10
    assert balistica.cep_efectivo(m, canon, arma, 10 * TILE, 0, 1, False, False) == base * 150 // 100
    assert balistica.cep_efectivo(m, canon, arma, 10 * TILE, 0, 1, True, False) == base
    assert balistica.cep_efectivo(m, canon, arma, 10 * TILE, 0, 0, False, True) == base // 2
    blanco = _unidad(m, 1, "infante", 30, 20)
    U.avanzar(m, 1)
    assert not balistica.observado(m, 0, blanco.x, blanco.y)
    _unidad(m, 0, "espia", 32, 22)
    U.avanzar(m, 1)
    assert balistica.observado(m, 0, blanco.x, blanco.y)
    assert not balistica.observado(m, 1, blanco.x, blanco.y)
    # el viento corre la granada hacia donde sopla, más cuanto más vuela
    m.viento = (0, 100)
    assert balistica.deriva(m, 10 * TILE) == (m.cat.balistica.viento_max * 10, 0)
    m.viento = (4, 50)
    assert balistica.deriva(m, 10 * TILE) == (0, m.cat.balistica.viento_max * 5)


def test_la_dispersion_de_la_artilleria_es_determinista():
    def fuego(semilla):
        m = U.mundo(semilla=semilla)
        canon = _unidad(m, 0, "canon_campana", 20, 20)
        blanco = _unidad(m, 1, "infante", 30, 20)
        blanco.vida = 10 ** 6
        m.comando(1, {"c": "mantener", "u": [blanco.id]})
        U.avanzar(m, 4)
        m.comando(0, {"c": "atacar", "u": [canon.id], "t": blanco.id})
        impactos = []
        for _ in range(40 * S):
            m.paso()
            impactos += [(ev[4], ev[5]) for _d, ev in m.eventos if ev[0] == "pro" and ev[1] == canon.id]
        return impactos, m.suma_control()
    a, b, c = fuego(5), fuego(5), fuego(6)
    assert a == b                           # misma semilla: las mismas granadas en el mismo lugar
    assert len(a[0]) >= 8 and len(set(a[0])) > len(a[0]) // 2      # dispersas, no todas en el blanco
    assert a[0] != c[0]


def test_cobertura_del_terreno_contra_la_fusileria():
    from salitre.red import instantanea as I
    from salitre.sim import combate
    from salitre.sim.mapa import COB_REFUGIO, COB_SOMBRA
    m = U.mundo(_de_terreno(".", [(30, 20, "#"), (30, 30, "T")]))
    roca = _unidad(m, 0, "infante", 31, 20)      # junto a una roca
    arbol = _unidad(m, 0, "infante", 29, 31)     # junto a un tamarugo
    raso = _unidad(m, 0, "infante", 40, 20)
    jinete = _unidad(m, 0, "cazador", 31, 19)    # la caballería no se pone a cubierto
    U.avanzar(m, 2)
    assert roca.cobertura == COB_REFUGIO
    assert arbol.cobertura == COB_REFUGIO | COB_SOMBRA
    assert raso.cobertura == 0 and jinete.cobertura == 0

    def recibe(u, tipo):
        return combate.calcular_danio(m.cat, 40, tipo, 0, 0, u, m.tick)

    assert recibe(roca, "fusil") == recibe(raso, "fusil") * 70 // 100
    assert recibe(arbol, "metralla") == recibe(raso, "metralla") * 70 // 100
    assert recibe(roca, "explosivo") == recibe(raso, "explosivo")      # contra la artillería, no
    reg = I.registro(m, arbol, False, m.tick)
    assert reg[7] & I.F_COBERTURA and reg[7] & I.F_SOMBRA
    # en marcha no está posicionada: pierde la cobertura
    m.comando(0, {"c": "mover", "u": [roca.id], "x": 31 * 32 + 16, "y": 40 * 32})
    U.avanzar(m, 4)
    assert roca.cobertura == 0


def test_determinismo_con_sed_formaciones_y_artilleria():
    """Dos ejércitos con cañones, carretas de agua y formaciones combaten en la pampa y el
    salar: con la misma semilla la partida es idéntica, granada por granada."""
    def batalla(semilla):
        marcas = [(x, y, ":") for x in range(26, 38) for y in range(10, 50)]
        m = U.mundo(_de_terreno(",", marcas + [(32, 8, "T"), (32, 52, "#")]), semilla=semilla)
        ids = {0: [], 1: []}
        for p, x in ((0, 18), (1, 46)):
            for k in range(8):
                ids[p].append(_unidad(m, p, "infante", x, 20 + 3 * k).id)
            ids[p].append(_unidad(m, p, "canon_campana", x - 4 if p == 0 else x + 4, 30).id)
            _unidad(m, p, "carreta_agua", x - 2 if p == 0 else x + 2, 32)
            _unidad(m, p, "granadero", x, 46)
        U.avanzar(m, 4)
        m.comando(0, {"c": "formacion", "u": ids[0], "f": "linea"})
        m.comando(1, {"c": "formacion", "u": ids[1], "f": "guerrilla"})
        m.comando(0, {"c": "atacar_mover", "u": ids[0], "x": 46 * 32, "y": 30 * 32})
        m.comando(1, {"c": "atacar_mover", "u": ids[1], "x": 18 * 32, "y": 30 * 32})
        U.avanzar(m, 90 * S)
        return m.suma_control(), sum(1 for u in m.unidades.values() if u.vivo)
    assert batalla(21) == batalla(21)


def test_ia_facil_llega_al_parque_de_artilleria():
    """Fácil forma 12 trabajadores y ORDEN_CONSTRUCCION pide 17 para la Central de Telégrafos y el
    Parque de Artillería: antes casi nunca pasaba del hospital. Su plan sigue ahora el mismo orden
    hasta el parque (sin el Estado Mayor ni el reducto) y no pide más trabajadores de los que forma.
    Abre como antes: lo que solo alcanza con el mínimo rebajado espera a su segunda barraca. A Normal
    y a Difícil el plan no les cambia."""
    from salitre.ia.ia import DIFICULTADES, IA, ORDEN_CONSTRUCCION, plan_de_obras

    def plan(dif):
        return [obra[:3] for obra in plan_de_obras(DIFICULTADES[dif])]
    facil = plan("facil")
    assert [t for t, _m, _c in facil] == [t for t, _m, _c in ORDEN_CONSTRUCCION][:len(facil)]
    assert facil[-1][0] == "parque_artilleria" and max(mi for _t, mi, _c in facil) == 12
    assert plan("dificil") == ORDEN_CONSTRUCCION
    # en Normal solo cambia la última, la tercera barraca, que con dos barracas no levanta
    assert plan("normal")[:-1] == ORDEN_CONSTRUCCION[:-1]

    def facil_con(*barracas):
        """Fácil con 12 trabajadores, salitre de sobra y en pie todo lo anterior al parque, con
        barracas en las casillas dadas."""
        m = U.mundo()
        obras = [("barracas", tx, 4) for tx in barracas] + [
            ("hospital_campana", 25, 4), ("barracon_instruccion", 30, 4), ("maestranza", 20, 13),
            ("caballeriza", 25, 13), ("central_telegrafos", 31, 13), ("molino_agua", 12, 8)]
        for tid, tx, ty in obras:
            m.crear_edificio(0, tid, tx, ty, construido=True)
        for k in range(6):
            m.crear_edificio(0, "deposito", 20 + 3 * k, 22, construido=True)
        for k in range(12 - len(U.de(m, 0, "trabajador"))):
            _unidad(m, 0, "trabajador", 6 + k % 4, 16 + k // 4)
        m.comando(0, {"c": "truco", "dinero": 1900, "agua": 1000, "revelar": True})
        U.avanzar(m, 4)
        ia = IA(m, 0, "facil")

        def jugar(segundos):
            for _ in range(segundos * S):
                ia.actualizar()
                m.paso()
        return m, jugar

    m, jugar = facil_con(20)                    # una barraca: primero la segunda, como antes
    jugar(10)
    assert len(U.de(m, 0, "barracas")) == 2 and not U.de(m, 0, "parque_artilleria")
    m, jugar = facil_con(20, 36)                # con las dos, el parque
    jugar(40)
    assert U.de(m, 0, "parque_artilleria")


def test_ia_retoma_la_obra_que_su_trabajador_dejo_a_medio_levantar():
    """Si el trabajador de una obra cae (o la deja), la obra queda a medio levantar. Antes la IA no la
    retomaba nunca: la obra ocupaba para siempre su cupo de obras, y Fácil, que hace una por vez, no
    volvía a levantar nada (en Morro de Arica, ni el molino que le destruyeron). Ahora manda a otro
    trabajador a terminarla con el comando reparar, salvo con el enemigo armado junto a la obra, y
    después sigue con su plan."""
    from salitre.ia.ia import IA
    m = U.mundo(U.mapa_llano(80, 80))
    m.crear_edificio(0, "barracas", 20, 4, construido=True)
    for k in range(6):
        m.crear_edificio(0, "deposito", 20 + 3 * k, 22, construido=True)
    for k in range(12 - len(U.de(m, 0, "trabajador"))):
        _unidad(m, 0, "trabajador", 6 + k % 4, 16 + k // 4)
    m.comando(0, {"c": "truco", "dinero": 1000, "revelar": True})
    U.avanzar(m, 4)
    # la maestranza: su trabajador llega, la levanta hasta casi la mitad y cae
    w = U.de(m, 0, "trabajador")[0]
    m.comando(0, {"c": "construir", "u": [w.id], "e": "maestranza", "tx": 20, "ty": 13})
    total = m.cat.edificios["maestranza"].tiempo * 100
    for _ in range(60 * S):
        m.paso()
        obra = next(iter(U.de(m, 0, "maestranza")), None)
        if obra is not None and obra.progreso * 100 >= total * 43:
            break
    m.matar(w, 0, -1)
    U.avanzar(m, 1)
    assert not obra.construido and not any(u.orden is not None and u.orden.obj == obra.id
                                           for u in m.unidades.values())
    # con un infante enemigo junto a la obra, espera: el trabajador caería también
    enemigo = _unidad(m, 1, "infante", 23, 16)
    U.avanzar(m, 4)                           # la visión se recalcula cada 4 ticks
    ia = IA(m, 0, "facil")
    ia._censo()
    ia._retomar_obras()
    assert not m.pendientes
    m.matar(enemigo, 0, -1)
    U.avanzar(m, 4)
    ia._censo()
    ia._retomar_obras()
    (cmd,) = [c for _p, c in m.pendientes]
    assert cmd["c"] == "reparar" and cmd["t"] == obra.id
    # el trabajador ya tiene obra en esta vuelta: otra orden pisaría la primera
    assert ia._constructor(obra.x, obra.y).id != cmd["u"][0]
    for _ in range(60 * S):
        ia.actualizar()
        m.paso()
    assert obra.construido
    # el cupo de una obra por vez quedó libre: sigue el plan, con el molino
    assert U.de(m, 0, "molino_agua")


def test_ia_forma_un_infante_si_la_tropa_de_las_barracas_pide_un_agua_que_no_hay():
    """Sin agua, las barracas elegían la cantinera (50 $ y 25 de agua) mientras hubiera menos de una
    por cada siete infantes, y se quedaban paradas con el dinero en caja: en Morro de Arica, Fácil,
    sin molino, juntó así 4 150 $. Ahora forman un infante; con agua, la cantinera. El infante, que no
    gasta agua, tampoco espera el agua que se guarda para la próxima obra, pero no toca su dinero."""

    def barracas_con(dinero, agua, reserva=(0, 0)):
        m, ia = _base_de_la_ia(infantes=7, dificultad="facil")
        m.crear_edificio(0, "hospital_campana", 36, 18, construido=True)
        j = m.jugadores[0]
        j.dinero, j.agua = dinero, agua
        ia._censo()
        ia.gasto = ia._comprometido()
        ia.reserva = reserva
        ia.reserva_pieza = False
        ia._produccion()
        m.paso()
        return [item[1] for item in U.de(m, 0, "barracas")[0].cola]

    assert barracas_con(1000, 100) == ["cantinera"]          # una por cada siete infantes
    assert barracas_con(1000, 0) == ["infante"]              # antes, nada
    # con la reserva de la próxima obra (la caballeriza: 150 $ y 100 de agua) y menos agua que eso
    assert barracas_con(1000, 60, (150, 100)) == ["infante"]
    assert barracas_con(180, 60, (150, 100)) == []           # el dinero de la obra no se toca


# ----------------------------------------------------------------------
# El roto chileno: fusil, corvo, ¡Al corvo! y curtido en el desierto
def _armas_de(m, u, segundos):
    """Las armas con que golpea la unidad en los próximos segundos (eventos "dis")."""
    armas = []
    for _ in range(int(segundos * S)):
        m.paso()
        armas += [ev[3] for _d, ev in m.eventos if ev[0] == "dis" and ev[1] == u.id]
    return armas


def test_el_roto_tira_con_el_fusil_y_pelea_con_el_corvo_cuerpo_a_cuerpo():
    from salitre.sim import combate
    m = U.mundo()
    roto = _unidad(m, 0, "roto", 30, 30)
    st = roto.st
    assert st.blanca.danio == 14 and st.danio == 5
    # a cuatro casillas tira con el Comblain, sin moverse de su lugar
    lejos = _unidad(m, 1, "infante", 34, 30)
    m.comando(1, {"c": "mantener", "u": [lejos.id]})
    x0 = roto.x
    armas = _armas_de(m, roto, 3)
    assert armas and set(armas) == {"fusil"}
    assert abs(roto.x - x0) < TILE // 4
    vida = lejos.vida
    # con el enemigo encima pelea con el corvo: más daño y su propia cadencia
    cerca = _unidad(m, 1, "infante", 30, 31)
    m.comando(1, {"c": "mantener", "u": [cerca.id]})
    m.comando(0, {"c": "atacar", "u": [roto.id], "t": cerca.id})
    antes = cerca.vida
    armas = _armas_de(m, roto, 2)
    assert "sable" in armas and "fusil" not in armas
    assert antes - cerca.vida >= 14 * armas.count("sable") - 1
    assert combate.enfriamiento_blanca(roto, m.tick) == st.blanca.enfriamiento
    del vida


def test_al_corvo_rompe_filas_y_carga_cuerpo_a_cuerpo():
    from salitre.sim import combate
    m = U.mundo()
    roto = _unidad(m, 0, "roto", 30, 30)
    roto.formacion = m.cat.formaciones["linea"]
    enemigo = _unidad(m, 1, "infante", 34, 30)
    m.comando(1, {"c": "mantener", "u": [enemigo.id]})
    U.avanzar(m, S)
    assert not combate.al_corvo(roto, m.tick)
    m.comando(0, {"c": "habilidad", "u": [roto.id], "h": "al_corvo"})
    U.avanzar(m, 1)
    h = m.cat.habilidades["al_corvo"]
    assert roto.formacion is None and combate.al_corvo(roto, m.tick)
    assert roto.mod("velocidad_pct", m.tick) == 40 and roto.mod("danio_pct", m.tick) == 25
    assert roto.cd["al_corvo"] > m.tick + h.enfriamiento - S
    # deja el fusil, cruza las cuatro casillas y golpea con el corvo (+25 %: 18 por golpe)
    armas = _armas_de(m, roto, 4)
    assert "sable" in armas
    assert armas[armas.index("sable"):].count("fusil") == 0
    assert not enemigo.vivo or combate.dist_borde(roto, enemigo) <= roto.st.blanca.alcance
    # pasados los 10 s vuelve a tirar desde su alcance
    U.avanzar(m, 7 * S)
    assert not combate.al_corvo(roto, m.tick)


def test_toda_la_tropa_seleccionada_lanza_al_corvo_a_la_vez():
    m = U.mundo()
    rotos = [_unidad(m, 0, "roto", 30, 30 + k) for k in range(3)]
    m.comando(0, {"c": "habilidad", "u": [r.id for r in rotos], "h": "al_corvo"})
    U.avanzar(m, 1)
    assert all(r.mod("cuerpo_a_cuerpo", m.tick) for r in rotos)
    assert sorted(ev[1] for _d, ev in m.eventos if ev[0] == "hab") == [r.id for r in rotos]
    # de nuevo antes de tiempo: no está lista
    m.comando(0, {"c": "habilidad", "u": [rotos[0].id], "h": "al_corvo"})
    U.avanzar(m, 1)
    assert any(d == 0 and ev[0] == "err" for d, ev in m.eventos)


def test_mantener_posicion_con_al_corvo_no_abandona_el_lugar():
    m = U.mundo()
    roto = _unidad(m, 0, "roto", 30, 30)
    enemigo = _unidad(m, 1, "infante", 34, 30)
    m.comando(1, {"c": "mantener", "u": [enemigo.id]})
    m.comando(0, {"c": "mantener", "u": [roto.id]})
    m.comando(0, {"c": "habilidad", "u": [roto.id], "h": "al_corvo"})
    x0 = roto.x
    armas = _armas_de(m, roto, 3)
    assert armas and set(armas) == {"fusil"}       # se queda y tira
    assert abs(roto.x - x0) < TILE // 4


def test_el_roto_curtido_gasta_la_mitad_del_agua_al_sol():
    m = U.mundo(_de_terreno(","))
    s = m.cat.sed
    roto = _unidad(m, 0, "roto", 10, 20)
    inf = _unidad(m, 0, "infante", 10, 24)
    assert roto.tipo.sed is not s and roto.tipo.sed.consumo == s.consumo // 2
    assert roto.tipo.sed.cantimplora == s.cantimplora and inf.tipo.sed is s
    for u, y in ((roto, 20), (inf, 24)):
        m.comando(0, {"c": "mover", "u": [u.id], "x": 60 * 32, "y": y * 32 + 16})
    U.avanzar(m, 10 * S)
    gasto_roto = s.cantimplora - roto.agua
    gasto_inf = s.cantimplora - inf.agua
    assert gasto_inf > 0
    assert abs(2 * gasto_roto - gasto_inf) <= 2 * s.consumo     # la mitad (un tick de diferencia)


def test_ia_chilena_forma_rotos_y_los_lanza_al_corvo():
    m, ia = _base_de_la_ia(infantes=9)
    m.crear_edificio(0, "barracon_instruccion", 36, 18, construido=True)
    m.crear_edificio(0, "hospital_campana", 40, 18, construido=True)
    j = m.jugadores[0]
    for k in range(2):
        _unidad(m, 0, "cantinera", 14 + k, 30)
        _unidad(m, 0, "ingeniero", 16 + k, 30)
    for k in range(2):
        _unidad(m, 0, "zapador", 18 + k, 30)
    j.dinero, j.agua = 2000, 500
    ia.reserva = (0, 0)
    ia._censo()
    assert ia._tropa_de_barracas(9) == "roto"          # uno por cada cinco infantes
    _unidad(m, 0, "roto", 20, 30)
    ia._censo()
    assert ia._tropa_de_barracas(9) == "roto"
    _unidad(m, 0, "roto", 21, 30)
    ia._censo()
    assert ia._tropa_de_barracas(9) == "infante"
    # con tropa enemiga a tiro de carrera, los dos rotos cargan juntos al corvo
    rotos = U.de(m, 0, "roto")
    roto = rotos[0]
    for k in range(2):
        _unidad(m, 1, "infante", roto.x // TILE + 3, roto.y // TILE + k)
    # un roto solo no carga: correría solo bajo el fuego
    solo = _unidad(m, 0, "roto", 60, 50)
    _unidad(m, 1, "infante", 63, 50)
    # ni dos rotos con caballería enemiga cerca, que los arrollaría
    otros = [_unidad(m, 0, "roto", 40 + k, 60) for k in range(2)]
    _unidad(m, 1, "infante", 43, 61)
    _unidad(m, 1, "granadero", 44, 60)
    U.avanzar(m, 5)
    ia._censo()
    ia._habilidades()
    m.paso()
    assert all(r.mod("cuerpo_a_cuerpo", m.tick) for r in rotos)
    assert not solo.mod("cuerpo_a_cuerpo", m.tick)
    assert not any(r.mod("cuerpo_a_cuerpo", m.tick) for r in otros)
