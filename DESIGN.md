# Diseño del panel

Idea central: **el carro es la batería**. La carrocería se pinta de naranja hasta el porcentaje real, con el borde difuminado, y conserva los reflejos, vidrios y ruedas. Arriba, una matriz de puntos muestra la potencia disponible y quién la usa; de ella baja el cable a cada carro.

`web/img/carro.webp` es el recorte y `web/img/carga.webp` la pintura naranja que se revela encima.

## Color

| Nombre | Valor | Uso |
|---|---|---|
| Fondo | `oklch(0.925 0.003 60)` | Superficie general |
| Papel | `oklch(0.985 0.003 60)` | Tarjetas de control y registro |
| Tinta | `oklch(0.2 0.006 60)` | Texto, energía de la red, acción principal |
| Gris | `oklch(0.47 0.006 60)` | Texto secundario |
| Naranja | `oklch(0.7 0.19 48)` | Batería de los carros y energía solar |
| Rojo | `oklch(0.52 0.2 25)` | Solo emergencia, falla y errores |
| Verde | `oklch(0.52 0.13 150)` | Solo confirmación y conexión |

El naranja es energía, nunca aviso. Los avisos llevan texto.

## Tipografía

Urbanist variable, guardada en `web/fuentes/` (licencia OFL). Números grandes en peso 300, etiquetas en 500, acciones en 600. No trae cifras tabulares: donde importa la alineación se fija el ancho de la columna.

## Estructura

- Ancho desde 1180 px: escena a la izquierda, control y registro a la derecha, histórico abajo. Todo en 100 % del alto.
- Menos de 1180 px (media pantalla): la escena arriba y lo demás debajo, con scroll.
- La escena no va en tarjeta. Solo el control, el registro y el histórico.

## Movimiento

Solo si representa algo: cuando hay potencia el cable corre y un brillo recorre la pintura, más rápido con más kW. Se apaga con `prefers-reduced-motion`.
