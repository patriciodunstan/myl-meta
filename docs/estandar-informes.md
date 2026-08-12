# Estándar de informes del metajuego

Reglas que todo informe generado desde estos datos debe cumplir, técnico o simple,
general o personal. Están escritas a partir de errores que ya cometimos: cada regla
existe porque algo salió mal sin ella.

---

## 1. Alcance temporal

**Nunca promediar entre periodos de banlist.** Cada banlist puede dar vuelta el
metajuego; un promedio de varios periodos describe un juego que no existió.

| Tipo de informe | Ventana |
|---|---|
| Panorama general | Los **4 periodos** más recientes |
| Ciclo en curso | **Solo el periodo vigente** |
| Personal — campo del rival | Misma ventana que el informe general equivalente |
| Personal — historial propio | **Todo**, porque son pocas partidas y es su registro completo |

La ventana se declara **arriba, con fechas exactas**, y se explica por qué se
acota. No basta con que esté en el método al final: quien lee el titular tiene que
saber de qué periodo habla.

**Aun dentro de la ventana, mirar periodo por periodo antes de afirmar algo.** Un
resultado agregado sobre 4 periodos puede estar cargado por uno solo. Caballero
salía en 52,0% sobre la ventana, pero era 54,2% en mayo y 50,8% en julio: la
ventaja estaba desapareciendo y el agregado lo escondía.

## 2. Ordenamiento

- **Series temporales: del más reciente al más antiguo.** Lo primero que se busca
  es lo que está pasando ahora.
- **Cantidades: de mayor a menor.**

## 3. Denominadores

**La presencia se calcula sobre el campo completo, nunca sobre el subconjunto que
pasa un umbral.** Filtrar razas por mínimo de partidas y luego repartir el 100%
entre las que quedaron infla a las sobrevivientes. En un periodo corto, donde casi
ninguna raza llega al mínimo, el error llega a duplicar cifras.

El umbral se aplica solo para **decidir qué filas se muestran**, jamás para el
denominador.

## 4. Incertidumbre

- **Intervalo de Wilson al 95%, siempre**, junto a cada porcentaje.
- **Marcar visualmente si el intervalo cruza el 50%.** Verde arriba, rojo abajo,
  gris si lo cruza. Un número puede verse alto y no significar nada.
- **Nunca presentar como hallazgo algo cuyo intervalo cruza el umbral relevante.**
- Para conteos e índices (títulos, conversión), **prueba binomial contra lo
  esperado**; con |z| < 2 se marca como ruido y va en gris. En un caso, 12 de 16
  filas de una tabla eran ruido y estaban presentadas como si todas dijeran algo.

## 5. Muestra

- **Mostrar el n junto a cada porcentaje.** Sin excepción.
- **Declarar los mínimos** usados para que una fila aparezca.
- Cuando la muestra no alcanza para una sección entera, **decirlo explícitamente**
  en vez de omitir la sección en silencio.

## 6. Reglas de conteo

- **Byes excluidos.** Se registran como partida ganada sin rival real; contarlos
  crea una raza fantasma que pierde el 100%.
- **Empates: medio punto** para cada lado. Son el 11% de las partidas.
- **Cada partida aporta dos observaciones**, una por lado, para medir por raza.
- **Asignación de periodo por fecha de inicio del torneo**, contra la fecha de
  vigencia declarada en el post de banlist — no la de publicación. Un torneo que
  arranca el mismo día de la vigencia cuenta en el periodo nuevo.

## 7. Subrazas

**Van siempre separadas.** Titán y Titán/Minotauro, Faraón y Faraón/Guerrero,
Defensor y Defensor/Druida, Faerie y Faerie/Goblin, Sombra/Drácula: son mazos
distintos, con cartas y plan propios, y sus winrates difieren hasta en 5 puntos.

Todo informe lleva **una nota que lo explique**, porque a primera vista parece un
error de los datos.

## 8. Fuentes

- **Atribución visible bajo el título**, no solo en el pie: de dónde salen los
  resultados, de dónde las banlists, el formato y el rango de fechas.
- **Sección de método** con la tabla de criterios.
- **Cuando dos partes del informe usan fuentes distintas, decirlo.** En los
  informes personales la presencia sale del circuito del jugador y el winrate del
  formato completo; sin esa aclaración alguien creería que el 45,6% es suyo.
- **No describir el mecanismo de obtención de los datos.** Se explica qué se midió
  y con qué criterios, no cómo se accede a la fuente.
- **Solo códigos públicos de jugador.** Nunca nombres ni datos de contacto.

## 9. Las dos audiencias

Todo informe general existe en dos versiones sobre **el mismo dato**.

**Versión técnica:** porcentajes con decimal, intervalos de confianza, n, matrices,
pruebas de significancia.

**Versión simple** — para jugadores que no trabajan con datos:

- Nada de decimales, intervalos ni palabras como «significativo» o «intervalo».
- Todo en **«de cada 100»** o «de cada 10», que es como la gente cuenta.
- Las razas se agrupan en **ganan un poco más / van parejas / pierden más**; esa
  agrupación *es* el intervalo de confianza, traducido.
- Abrir por lo concreto: cómo es un torneo típico, qué cambió, a qué te enfrentas.
- Advertir la magnitud real: nadie gana el 70%; la mejor gana 53 de cada 100.
- La incertidumbre se comunica **sin nombrarla**: «de todas las razas solo dos
  tienen respaldo suficiente; del resto todavía no se puede decir nada».

## 10. Qué incluir y qué advertir

**Incluir todo lo que el dato permita calcular, marcando qué es firme y qué es
provisional.** Los dos extremos son errores:

- Omitir una sección por precaución deja al lector sin información que existía.
- Publicarla sin advertencia lo hace sacar conclusiones que el dato no sostiene.

Una matriz con 25 partidas por casilla se publica **con el n en cada celda y una
nota que diga que el margen ronda los ±14 puntos**.

Todo informe cierra con **qué no puede decir**: no hay listas de mazos (solo
razas), no hay registro juego a juego, y qué porcentaje de partidas queda fuera por
no ser al mejor de tres.

## 11. Un solo generador por familia de informe

Las reglas de arriba se cumplen solas si todos los informes de una familia salen
del mismo código. Parchear un informe a mano garantiza que se desincronice del
resto, y ya pasó: un informe personal quedó con datos viejos y con el campo
calculado sobre todos los periodos mientras el otro usaba la ventana.

| Familia | Generador |
|---|---|
| Datos del panorama general | `scripts/recalcular_general.py` |
| Informes personales | `scripts/generar_informe_personal.py CL23227 CL22961 …` |

**Cuando entren datos nuevos, se regeneran todos, no uno.** Si un informe necesita
algo que el generador no hace, se agrega al generador — nunca al HTML.

## 12. Verificación antes de publicar

Leer el informe completo y comprobar:

- [ ] **Cada cifra del texto coincide con su tabla.** Un titular decía que Caballero
      subía del 14% al 19,7% mientras la tabla mostraba 18,8% bajando a 16,2%: la
      subida era de periodos que la ventana ya había excluido.
- [ ] La ventana declarada arriba coincide con la que usan todos los cálculos.
- [ ] Las series temporales van del más reciente al más antiguo.
- [ ] Ninguna afirmación se apoya en un intervalo que cruza el 50%.
- [ ] Los porcentajes de presencia usan denominador completo.
- [ ] Cada porcentaje tiene su n a la vista.
- [ ] La fuente aparece antes del primer scroll.
- [ ] Nada describe cómo se obtienen los datos.

**Cuando un número corrige algo dicho antes, decirlo en el informe y al usuario.**
No silenciosamente.
