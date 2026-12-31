# Arte hecho fuera del juego

Lo que se pone en esta carpeta reemplaza, unidad por unidad, a lo que el cliente 3D
dibuja por código. Lo que falta se sigue viendo como siempre, así que se puede
agregar de a poco. El código que lo carga está en `codigo/mundo/arte.gd`.

Hasta ahora: la cantinera chilena (retrato y modelo 3D, sin esqueleto) y el infante de
línea chileno (modelo 3D con esqueleto y cuatro animaciones).

## Retratos (la ficha de la batalla y el Archivo histórico)

`retratos/<tipo>_<nación>.png`, o `retratos/<tipo>.png` para todas las naciones.
Por ejemplo `retratos/cantinera_chile.png`. Vertical, 4:5 (por ejemplo 400×500 px).

## Modelos 3D

`unidades/<forma>/<forma>_<nación>.glb`, o `unidades/<forma>/<forma>.glb` para todas
las naciones. Por ejemplo `unidades/cantinera/cantinera_chile.glb`. La forma es la
del catálogo (`datos/catalogo.json`, campo `forma` de cada tipo).

- glTF binario (`.glb`); alrededor de 10 000 a 15 000 triángulos y texturas de 1024 px
  (un archivo de pocos MB). Al importarlo, Godot saca las texturas que trae adentro a
  archivos `.png` junto al modelo: se suben con él.
- Los pies en el suelo; la escala y el frente se ajustan solos.
- Si trae esqueleto y animaciones (estar quieto, marchar, la acción —curar, hacer
  fuego— y caer), se usan: se reconocen por sus nombres usuales (`idle`, `walk`,
  `heal`, `fire`, `death`…); si se llaman de otra manera, un `.json` con el mismo
  nombre del modelo dice cuál es cuál.
- Si no las trae, la figura se bambolea al marchar (como un soldadito llevado de la
  mano), se inclina en la acción y cae de espaldas, como las figuras del juego.
- Cada figura empieza sus animaciones en bucle en un momento al azar, para que una tropa
  no marche ni respire toda al mismo compás.
- No hace falta pintar el color del jugador: la figura va sobre una peana de ese color
  (más ancha si el modelo pisa ancho, como una falda).
- Los materiales quedan casi mates: una pintura ya trae su luz, y el reflejo del sol
  del juego la destiñe.

El `.json` (todo optativo):

```json
{
  "animaciones": {"quieto": "Idle", "marcha": "Walking", "accion": "Giving", "muerte": "Dying"},
  "alto": 1.04,
  "giro": 90,
  "marcha": 1.0,
  "brillo": 0.15
}
```

- `alto`: alto de la figura en casillas (por omisión, el de la figura del juego).
- `giro`: grados para que mire al frente (por omisión 90, porque un glTF mira hacia +Z;
  la cantinera, que camina un poco de lado en su lámina, usa 111).
- `marcha`: casillas por segundo que avanza la animación de marchar a velocidad normal.
- `brillo`: reflejo especular de sus materiales, de 0 a 1 (por omisión 0,15).

Para revisar un modelo sin jugar:

    godot --path godot --rendering-method gl_compatibility -s res://pruebas/vitrina.gd -- \
        --faccion=chile --vista=tropas --enfocar=cantinera --salida=/tmp/cantinera.png

## Modelos sin color o sin animaciones

Si la herramienta que convierte la imagen en 3D entrega solo la forma (sin textura),
`herramientas/pintar_modelo.py` la pinta con su lámina de referencia y la deja aquí. Si
trae esqueleto (el «rig» de Hi3D) pero no animaciones, `herramientas/armar_modelo.py`
la aligera conservando el esqueleto y los pesos, la pinta igual y le hace las animaciones
de la infantería (quieto, marcha, fuego y muerte). La lámina, el modelo original y la
receta de cada uno están en `arte_fuente/` (ver su LEEME). Así se hicieron la cantinera
(la primera) y el infante (la segunda).

`pruebas/arte/figura_prueba.glb` es un muñeco de ejemplo para las pruebas (no va en el
juego); `pruebas/hacer_figura_prueba.gd` lo vuelve a generar.

## Ficha para la lámina: el roto chileno

Por ahora el roto se dibuja por código (`Modelos._a_pie`, forma `roto`). Su modelo iría en
`unidades/roto/roto_chile.glb`, y la lámina para Hi3D o Kimi debería mostrar:

- Un hombre del pueblo de 1879–1880, movilizado en los batallones cívicos (el Atacama
  se formó con mineros): peón, gañán o minero, moreno, de bigote, curtido por el sol.
- Chupalla de paja de ala ancha y plana, de copa baja, con cinta negra.
- Camisa de tocuyo color crudo, abierta al cuello y arremangada hasta el codo.
- Faja ancha azul a la cintura, en lugar del correaje.
- Pantalón rojo del ejército (lo único del uniforme), arremangado a media canilla.
- Ojotas de cuero, con las canillas al aire.
- El fusil Comblain en la mano derecha y el **corvo** en la izquierda: un cuchillo corto de
  hoja curva, con la punta vuelta hacia adentro como una garra.
- Animaciones: quieto, marcha, fuego con el Comblain, el tajo del corvo (alzarlo y bajarlo)
  y muerte. Hoy un modelo de esta carpeta tiene una sola animación de acción (el fuego).
  Para el tajo del corvo habrá que sumar una segunda acción en `codigo/mundo/arte.gd`.
  Mientras tanto, la figura dibujada por código hace el tajo con su brazo izquierdo.
