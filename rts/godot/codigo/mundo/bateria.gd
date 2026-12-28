## Las piezas de artillería con su tiro y su dotación, como las llevaba cada ejército: el cañón
## de campaña con su avantrén y seis caballos en tres parejas (un conductor montado en el de la
## izquierda de cada una), el de montaña desarmado a lomo de mula, con sus arrieros, y la
## ametralladora con un avantrén ligero y dos caballos. Cada pieza lleva su jefe y sus
## sirvientes: seis la de campaña, cuatro la de montaña y tres la ametralladora.
##
## En marcha, la pieza va enganchada al avantrén con la flecha en alto y el tiro tira delante;
## unos sirvientes van sentados en el cofre y los demás a pie. En batería, la pieza mira al
## enemigo con cada sirviente en su puesto (el apuntador de rodillas en la flecha, el cargador
## y el del cierre a los lados de la culata, el del tirafrictor atrás y los proveedores yendo y
## viniendo con las granadas) y el tiro espera detrás, vuelto hacia la retaguardia. Entre una y
## otra, la maniobra: se suelta la flecha, bajan los sirvientes, el tiro da la vuelta por la
## derecha y la pieza se gira hacia el enemigo; al revés para volver a marchar. El cañón de
## montaña se arma con el tubo, la cureña y las ruedas que traen las mulas.
##
## La pieza queda siempre en el lugar de la unidad (de ahí salen los disparos y ahí va el
## anillo de selección); en marcha, el tiro va delante. Todo se dibuja agrupado, como el resto
## de las tropas (Tropas._grupo), con las piernas, las patas y las ruedas animadas.
extends RefCounted

const Modelos = preload("res://codigo/mundo/modelos.gd")

const ESCALA := 1.15             # el conjunto (las tropas a pie van a 1,45)
const PAREJA := 0.56             # de una pareja del tiro a la siguiente
const TRONCOS := 0.46            # del eje del avantrén a la pareja de troncos
const LADO_PAREJA := 0.105       # cada caballo de la pareja, a un lado de la lanza
const EJE := 0.14                # alto del eje de la pieza
const ALZA_FLECHA := 0.28        # radianes que se levanta la pieza enganchada (la flecha en el gancho)
const PAREJAS := {"canon_campana": 3, "gatling": 1}
const SENTADOS := {"canon_campana": 3, "gatling": 2}
# del eje de la pieza al del avantrén: enganchado (adelante) y en batería (atrás)
const AVANTREN := {"canon_campana": [0.54, -1.37], "gatling": [0.54, -1.2]}
# la maniobra entera, en segundos (la de campaña tarda lo que la simulación en emplazarla)
const MANIOBRA := {"canon_campana": 1.8, "gatling": 1.2, "canon_montana": 0.9}
const IDA_Y_VUELTA := 4.0        # segundos que tarda un proveedor en ir a la pieza y volver

var tropas
var est
var cat
var ter
var registrar := false           # las pruebas leen lo que se dibujó en el último cuadro
var registro := {}               # id -> [[nombre, Transform3D en el marco de la pieza], ...]
var _base := Transform3D.IDENTITY
var _lista: Array = []
var _resalte := 0.0
var _a_bateria := true           # la maniobra va hacia la batería (o vuelve a la marcha)


func _init(t) -> void:
	tropas = t
	est = t.est
	cat = t.cat
	ter = t.ter


## Dibuja la pieza e con su tiro y su dotación. a es su animación (posición, rumbo, fase y paso
## de la marcha); accion, el retroceso del último disparo (0 a 1).
func dibujar(e, a: Dictionary, delta: float, accion: float) -> void:
	var forma: String = e.tipo["forma"]
	var color: Color = est.color(e.dueno)
	var b: Dictionary = a.get("bat", {})
	if b.is_empty() or b["color"] != color:
		b = {"t": -1.0, "fijo": 0.0, "color": color, "m": _mallas(e, forma, color), "puntos": []}
		a["bat"] = b
	var objetivo := _objetivo(e, a, b, forma)
	if float(b["t"]) < 0.0:
		b["t"] = objetivo         # recién vista: sin maniobra
	b["t"] = move_toward(float(b["t"]), objetivo, delta / float(MANIOBRA[forma]))
	_base = Transform3D(Basis(Vector3.UP, float(a["rumbo"])).scaled(Vector3.ONE * ESCALA), a["pos"])
	_resalte = 1.0 if e.id == tropas.resaltado else 0.0
	_a_bateria = objetivo > 0.5
	_lista = []
	if forma == "canon_montana":
		_montana(b, a, float(b["t"]), accion)
	else:
		_enganchada(b, a, forma, float(b["t"]), accion)
	if registrar:
		registro[e.id] = _lista


## Si la pieza está en batería (1) o en marcha (0). La de campaña sigue a la simulación, que la
## emplaza; las otras tiran sin emplazarse: entran en batería al hacer fuego y salen al marchar.
func _objetivo(e, a: Dictionary, b: Dictionary, forma: String) -> float:
	if forma == "canon_campana":
		var emplazada: bool = (e.fl & cat.bandera("EMPLAZADA")) != 0
		var emplazando: bool = (e.fl & cat.bandera("EMPLAZANDO")) != 0
		return 1.0 if emplazada != emplazando else 0.0
	if float(a["paso"]) > 0.5:
		b["fijo"] = 0.0
	elif est.reloj() - float(e.ultimo_disparo) < 1.0:
		b["fijo"] = 1.0
	return b["fijo"]


## Puntos del conjunto para elegirlo con el ratón (además del de la unidad): el tiro y el
## avantrén, o la recua.
func puntos(a: Dictionary) -> Array:
	return a.get("bat", {}).get("puntos", [])


func _mallas(e, forma: String, color: Color) -> Dictionary:
	var fac: String = est.faccion(e.dueno)
	var base: Dictionary = cat.uniforme_base(fac)
	var m := {"jefe": Modelos.jefe_pieza(base, color, fac), "peana": Modelos.peana(color)}
	for pose in ["pie", "rodilla", "granada", "escobillon", "tirafrictor"]:
		m[pose] = Modelos.artillero(base, color, fac, pose)
	if forma == "canon_montana":
		for j in 2:
			m["mula%d" % j] = Modelos.mula(base, color, fac, j, "vacia")
		m["mula_cofres"] = Modelos.mula(base, color, fac, 1, "cofres")
		for parte in ["tubo", "curena", "rueda"]:
			m[parte] = Modelos.parte_montana(parte)
	else:
		m["pieza"] = Modelos.pieza(forma)
		m["avantren"] = Modelos.avantren(base, color, fac, forma, 0)
		m["sentados"] = Modelos.avantren(base, color, fac, forma, SENTADOS[forma])
		for j in 3:
			m["tiro%d" % j] = Modelos.caballo_tiro(base, color, fac, j, false)
			m["conductor%d" % j] = Modelos.caballo_tiro(base, color, fac, j, true)
	return m


## Pone una figura del conjunto. local está en el marco de la pieza (x hacia adelante, en
## unidades del modelo) y su altura es sobre el suelo, que se toma donde cae la figura.
func _poner(nombre: String, malla: Mesh, local: Transform3D, dato: Vector4) -> void:
	var t := _base * local
	t.origin.y = ter.altura_en(t.origin.x, t.origin.z) + local.origin.y * ESCALA
	dato.w = _resalte
	tropas._grupo(malla).agregar(t, dato)
	if registrar:
		_lista.append([nombre, local])


static func _en(p: Vector3, giro := 0.0) -> Transform3D:
	return Transform3D(Basis(Vector3.UP, giro), p)


## Hacia dónde mira quien va de a hacia b (en el marco de la pieza).
static func _rumbo(a: Vector3, b: Vector3, si_quieto: float) -> float:
	var d := b - a
	if d.length_squared() < 1e-6:
		return si_quieto
	return -atan2(d.z, d.x)


## Un sirviente que va de su lugar en la marcha a su puesto en la batería (u: 0 a 1). Camina
## mirando hacia donde va y al llegar toma su pose.
func _sirviente(m: Dictionary, desde: Vector3, puesto: Vector3, giro_puesto: float, pose: String, u: float,
		quieto: Vector4, accion: float) -> void:
	var p := desde.lerp(puesto, u)
	var de_pie: String = "pie" if pose == "rodilla" else pose
	if u <= 0.0:
		_poner("sirviente", m[de_pie], _en(p), quieto)
	elif u >= 1.0:
		_poner("sirviente", m[pose], _en(p, giro_puesto), Vector4(0, 0, accion, 0))
	else:
		var giro := _rumbo(desde, puesto, giro_puesto) if _a_bateria else _rumbo(puesto, desde, 0.0)
		_poner("sirviente", m[de_pie], _en(p, giro), Vector4(tropas._t * 7.0, 1.0, 0, 0))


## Un proveedor que va y viene con las granadas entre la munición y la pieza.
func _proveedor(m: Dictionary, municion: Vector3, pieza: Vector3, desfase: float) -> void:
	var ang: float = tropas._t * TAU / IDA_Y_VUELTA + desfase
	var u := 0.5 - 0.5 * cos(ang)
	var va := sin(ang) >= 0.0
	var p := municion.lerp(pieza, u)
	var paso := clampf(absf(sin(ang)) * 2.0, 0.0, 1.0)
	_poner("proveedor", m["granada"], _en(p, _rumbo(municion, pieza, 0.0) + (0.0 if va else PI)),
			Vector4(tropas._t * 7.0, paso, 0, 0))


# ----------------------------------------------------------------------
# Cañón de campaña y ametralladora: la pieza, su avantrén y el tiro

## El tiro y el avantrén, en su propio marco (el avantrén en el origen, los caballos hacia +x),
## llevado al marco de la pieza.
func _tiro(m: Dictionary, forma: String, marco: Transform3D, sentados: bool, dato: Vector4) -> void:
	_poner("avantren", m["sentados" if sentados else "avantren"], marco, dato)
	for p in PAREJAS[forma]:
		var x: float = TRONCOS + p * PAREJA
		_poner("conductor", m["conductor%d" % (p % 3)], marco * _en(Vector3(x, 0, -LADO_PAREJA)), dato)
		_poner("caballo", m["tiro%d" % ((p + 1) % 3)], marco * _en(Vector3(x, 0, LADO_PAREJA)), dato)


func _enganchada(b: Dictionary, a: Dictionary, forma: String, t: float, accion: float) -> void:
	var m: Dictionary = b["m"]
	var fase: float = a["fase"]
	var paso: float = a["paso"]
	var marcha := Vector4(fase, paso, 0, 0)
	var suelta := smoothstep(0.0, 0.12, t)       # la flecha, del gancho al suelo
	var vuelta := smoothstep(0.12, 0.85, t)      # el tiro da la vuelta por la derecha
	var giro := smoothstep(0.3, 0.75, t)         # la pieza se vuelve hacia el enemigo
	var camino := smoothstep(0.1, 0.6, t)        # los sirvientes van a sus puestos
	# el tiro: enganchado adelante; en batería, atrás y vuelto hacia la retaguardia
	var xs: Array = AVANTREN[forma]
	var ida := Vector3(xs[0], 0, 0)
	var pivote := Vector3((float(xs[0]) + float(xs[1])) / 2.0, 0, 0)
	var g := Basis(Vector3.UP, -PI * vuelta)
	var marco := Transform3D(g, pivote + g * (ida - pivote))
	var dato_tiro := marcha
	if vuelta > 0.0 and vuelta < 1.0:
		dato_tiro = Vector4(tropas._t * 7.0, 1.0, 0, 0)
	elif t >= 1.0:
		dato_tiro = Vector4(fase, 0.0, 0, 0)
	_tiro(m, forma, marco, t < 0.08, dato_tiro)
	b["puntos"] = [_base * (marco * Vector3(TRONCOS + PAREJA * (PAREJAS[forma] - 1) / 2.0, 0.4, 0)),
			_base * (marco * Vector3(0, 0.3, 0))]
	# la pieza: enganchada, al revés y con la flecha en alto; en batería, hacia el enemigo
	var alza := ALZA_FLECHA * (1.0 - suelta)
	var cabeceo := Transform3D(Basis(Vector3.BACK, -alza), Vector3(0, EJE, 0)) * _en(Vector3(0, -EJE, 0))
	var pieza := _en(Vector3.ZERO, PI * (1.0 - giro)) * cabeceo
	var ruedas := -fase if giro < 0.5 else fase
	_poner("pieza", m["pieza"], pieza, Vector4(ruedas, paso, accion if t >= 1.0 else 0.0, 0))
	_poner("peana", m["peana"], Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * 2.0), Vector3.ZERO), Vector4.ZERO)
	# el jefe de pieza, a caballo
	var jefe_ida := Vector3(0.8, 0, -0.42)
	var jefe_puesto := Vector3(-0.6, 0, -0.55)
	var pj := jefe_ida.lerp(jefe_puesto, camino)
	if camino > 0.0 and camino < 1.0:
		var giro_jefe := _rumbo(jefe_ida, jefe_puesto, 0.0) if _a_bateria else _rumbo(jefe_puesto, jefe_ida, 0.0)
		_poner("jefe", m["jefe"], _en(pj, giro_jefe), Vector4(tropas._t * 6.0, 1.0, 0, 0))
	else:
		_poner("jefe", m["jefe"], _en(pj), marcha if camino <= 0.0 else Vector4.ZERO)
	# los sirvientes: los del cofre bajan junto al avantrén; los de a pie van a sus puestos
	var atras := float(xs[1])
	if forma == "canon_campana":
		var bajan := [ida + Vector3(-0.06, 0, -0.3), ida + Vector3(-0.06, 0, 0.3), ida + Vector3(0.16, 0, 0.3)]
		var a_pie := [Vector3(0.62, 0, 0.42), Vector3(-0.58, 0, 0.18), Vector3(-0.58, 0, -0.18)]
		var puestos := [
				[Vector3(-0.38, 0, -0.1), 0.0, "rodilla"],           # apuntador, en la flecha
				[Vector3(-0.12, 0, 0.27), PI / 2.0, "escobillon"],   # cargador
				[Vector3(-0.12, 0, -0.27), -PI / 2.0, "pie"],        # sirviente del cierre
				[Vector3(-0.3, 0, 0.44), 0.6, "tirafrictor"],        # el del tirafrictor
		]
		_dotacion(m, t, camino, bajan, a_pie, puestos, marcha, accion, 3)
		if t >= 1.0:
			_proveedor(m, Vector3(atras + 0.25, 0, 0.22), Vector3(-0.28, 0, 0.22), 0.0)
			_proveedor(m, Vector3(atras + 0.25, 0, -0.18), Vector3(-0.3, 0, -0.16), PI)
		elif camino > 0.0:
			_sirviente(m, a_pie[1], Vector3(-0.28, 0, 0.22), 0.0, "granada", camino, marcha, 0.0)
			_sirviente(m, a_pie[2], Vector3(-0.3, 0, -0.16), 0.0, "granada", camino, marcha, 0.0)
		else:
			for p in [a_pie[1], a_pie[2]]:
				_poner("sirviente", m["granada"], _en(p), marcha)
	else:
		var bajan := [ida + Vector3(-0.06, 0, -0.28), ida + Vector3(-0.06, 0, 0.28)]
		var a_pie := [Vector3(-0.5, 0, 0.12)]
		var puestos := [
				[Vector3(-0.06, 0, 0.24), PI / 2.0, "pie"],          # el de la manivela
				[Vector3(-0.04, 0, -0.22), -PI / 2.0, "pie"],        # el cargador
		]
		_dotacion(m, t, camino, bajan, a_pie, puestos, marcha, accion, 2)
		if t >= 1.0:
			_proveedor(m, Vector3(atras + 0.25, 0, 0.22), Vector3(-0.25, 0, 0.26), 0.0)
		elif camino > 0.0:
			_sirviente(m, a_pie[0], Vector3(-0.25, 0, 0.26), 0.0, "granada", camino, marcha, 0.0)
		else:
			_poner("sirviente", m["granada"], _en(a_pie[0]), marcha)


## Los sirvientes de los puestos fijos: los primeros van sentados en el cofre hasta que bajan
## (t >= 0,08) y caminan desde donde bajaron; los demás caminan desde su lugar en la marcha.
func _dotacion(m: Dictionary, t: float, camino: float, bajan: Array, a_pie: Array, puestos: Array,
		marcha: Vector4, accion: float, sentados: int) -> void:
	for j in puestos.size():
		var pu: Array = puestos[j]
		if j < sentados:
			if t < 0.08:
				continue          # van en el cofre (son parte del avantrén)
			_sirviente(m, bajan[j], pu[0], pu[1], pu[2], camino, Vector4.ZERO, accion)
		else:
			_sirviente(m, a_pie[j - sentados], pu[0], pu[1], pu[2], camino, marcha, accion)


# ----------------------------------------------------------------------
# Cañón de montaña: la recua y la pieza armada

# las mulas en marcha (dos filas) y en batería (atrás, vueltas hacia la retaguardia)
const RECUA_MARCHA := [Vector3(0.62, 0, -0.2), Vector3(0.0, 0, -0.2), Vector3(-0.62, 0, -0.2),
		Vector3(0.32, 0, 0.22), Vector3(-0.3, 0, 0.22)]
const RECUA_BATERIA := [Vector3(-1.05, 0, -0.52), Vector3(-1.05, 0, -0.18), Vector3(-1.05, 0, 0.16),
		Vector3(-1.05, 0, 0.5), Vector3(-1.5, 0, 0.0)]
# cada parte de la pieza sobre su mula (en el marco de la mula) y armada (en el de la pieza)
const CARGAS := {
	"tubo": [0, Vector3(-0.02, 0.27, 0), Vector3.ZERO],
	"curena": [1, Vector3(0.08, 0.34, 0), Vector3.ZERO],
	"rueda_i": [2, Vector3(-0.01, 0.2, -0.13), Vector3(0, 0, -0.13)],
	"rueda_d": [2, Vector3(-0.01, 0.2, 0.13), Vector3(0, 0, 0.13)],
}


func _montana(b: Dictionary, a: Dictionary, t: float, accion: float) -> void:
	var m: Dictionary = b["m"]
	var marcha := Vector4(a["fase"], a["paso"], 0, 0)
	var arma := smoothstep(0.15, 0.6, t)         # las partes, de las mulas a la pieza armada
	var recua := smoothstep(0.25, 0.9, t)        # las mulas, a su lugar atrás
	var camino := smoothstep(0.05, 0.6, t)
	var mulas: Array[Transform3D] = []
	for j in RECUA_MARCHA.size():
		var p: Vector3 = RECUA_MARCHA[j].lerp(RECUA_BATERIA[j], recua)
		var tm := _en(p, -PI * recua)
		mulas.append(tm)
		var malla: Mesh = m["mula_cofres"] if j >= 3 else m["mula%d" % (j % 2)]
		var dato := marcha
		if recua > 0.0 and recua < 1.0:
			dato = Vector4(tropas._t * 6.0 + j, 1.0, 0, 0)
		elif t >= 1.0:
			dato = Vector4.ZERO
		_poner("mula", malla, tm, dato)
	b["puntos"] = [_base * Vector3(0, 0.4, 0), _base * (mulas[0] * Vector3(0, 0.4, 0))]
	for nombre in CARGAS:
		var c: Array = CARGAS[nombre]
		var sobre_mula: Transform3D = mulas[c[0]] * _en(c[1])
		var armada := _en(c[2])
		var tp := sobre_mula.interpolate_with(armada, arma)
		var malla: Mesh = m["rueda"] if nombre.begins_with("rueda") else m[nombre]
		_poner(nombre, malla, tp, Vector4(0, 0, accion if nombre == "tubo" and t >= 1.0 else 0.0, 0))
	if arma > 0.05:
		_poner("peana", m["peana"], Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * 2.0 * arma), Vector3.ZERO),
				Vector4.ZERO)
	# el jefe y los sirvientes, a pie
	var a_pie := [Vector3(1.0, 0, 0.32), Vector3(-1.1, 0, -0.22), Vector3(-1.1, 0, 0.08), Vector3(-1.1, 0, 0.4)]
	var puestos := [
			[Vector3(-0.33, 0, -0.08), 0.0, "rodilla"],          # apuntador
			[Vector3(-0.09, 0, 0.22), PI / 2.0, "granada"],      # cargador
			[Vector3(-0.09, 0, -0.22), -PI / 2.0, "tirafrictor"],  # el del cierre y el tirafrictor
	]
	for j in puestos.size():
		var pu: Array = puestos[j]
		_sirviente(m, a_pie[j], pu[0], pu[1], pu[2], camino, marcha, accion)
	var municion: Vector3 = RECUA_BATERIA[3] + Vector3(0.25, 0, -0.1)
	if t >= 1.0:
		_proveedor(m, municion, Vector3(-0.2, 0, 0.3), 0.0)
	else:
		_sirviente(m, a_pie[3], Vector3(-0.2, 0, 0.3), 0.0, "granada", camino, marcha, 0.0)
	_sirviente(m, Vector3(1.15, 0, -0.05), Vector3(-0.5, 0, -0.42), 0.0, "pie", camino, marcha, 0.0)
