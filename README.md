# Adaptive Deduplication Study

## 1. Descripción

Proyecto de investigación experimental sobre algoritmos de deduplicación adaptativa de eventos en streaming.

El objetivo es comparar diferentes algoritmos bajo distintos escenarios de carga, evaluando su capacidad de detección de duplicados, consumo de memoria y rendimiento.

Se utilizará [LinearRoad](https://github.com/antonis-papaioannou/linearRoad) como generador de eventos.

## 2. Estructura del proyecto

```text
AdaptiveDeduplicationStudy-/
│
├── external/
│   └── linearRoad/       # Generador LinearRoad
│
├── data/
│   ├── raw/              # Datos originales
│   └── processed/        # Trazas con duplicados y datos procesados
│
├── scenarios/            # Configuración de escenarios experimentales
│
├── src/
│   ├── data/
│   │   ├── parser.py
│   │   └── duplicate_injector.py
│   │
│   ├── benchmark/        # Runner y cálculo de métricas
│   ├── baselines/        # Algoritmos de referencia
│   └── adapters/         # Integración de algoritmos
│
├── results/
│   ├── raw/
│   ├── summary/
│   └── plots/
│
├── main.py
├── requirements.txt
├── .gitignore
└── README.md
```

## 3. Requisitos

- Git
- Java
- Maven
- Python 3

Actualmente, los módulos de procesamiento de datos utilizan solamente la biblioteca estándar de Python.

## 4. Preparación del proyecto

Clonar el repositorio principal y sus submódulos:

```bash
git clone --recurse-submodules https://github.com/TU_USUARIO/AdaptiveDeduplicationStudy-.git

cd AdaptiveDeduplicationStudy-
```

Si ya se clonó el repositorio sin sus submódulos:

```bash
git submodule update --init --recursive
```

## 5. Generación de datos con LinearRoad

El generador se encuentra en:

```text
external/linearRoad/generator/
```

### 5.1. Configuración inicial

Entrar al directorio del generador:

```bash
cd external/linearRoad/generator
```

El repositorio presenta una discrepancia entre la clase principal configurada en Maven y el paquete real de la clase `Main`.

Para corregirla localmente:

```bash
sed -i 's/linearroad_generator_v2.Main/lr_generator.Main/' pom.xml
```

Comprobar el cambio:

```bash
grep -n mainClass pom.xml
```

Compilar el proyecto:

```bash
mvn clean package
```

### 5.2. Ejecutar una simulación

Regresar a la raíz del proyecto antes de preparar los directorios o ejecutar los comandos:

```bash
cd ../../..
```

Crear el directorio de salida:

```bash
mkdir -p data/raw
```

Entrar nuevamente al generador:

```bash
cd external/linearRoad/generator
```

Ejecutar una simulación de prueba:

```bash
mvn exec:java -Dexec.args="-x 1 -d 300 -v 200 -s -f ../../../data/raw/linearroad-small.dat"
```

Parámetros utilizados:

| Parámetro | Descripción |
|---|---|
| `-x 1` | Una autopista |
| `-d 300` | Duración solicitada de la simulación |
| `-v 200` | Vehículos por autopista |
| `-s` | Modo de simulación |
| `-f` | Archivo de salida |

**Nota:** Se utiliza `-v 200` en esta prueba porque valores pequeños pueden provocar un error de división entera durante la inicialización de vehículos. El generador muestra una duración de 301 segundos al utilizar `-d 300`.

El generador escribe los eventos en el archivo de salida. Para evitar acumular datos de ejecuciones anteriores, eliminar el archivo antes de repetir una simulación:

```bash
rm -f ../../../data/raw/linearroad-small.dat
```

### 5.3. Comprobar los datos generados

Desde el directorio `external/linearRoad/generator`:

```bash
ls -lh ../../../data/raw/
wc -l ../../../data/raw/linearroad-small.dat
head -n 20 ../../../data/raw/linearroad-small.dat
```

Primera generación de prueba:

- Reportes generados: 59.616.
- Tamaño aproximado: 2,5 MB.
- Formato: CSV.
- Tipo de evento observado: `0` (reporte de posición).

## 6. Procesamiento de eventos

### 6.1. Formato de los eventos

LinearRoad genera registros con 15 campos:

| Campo | Descripción |
|---|---|
| `type` | Tipo de evento |
| `time` | Tiempo del evento |
| `vid` | Identificador del vehículo |
| `speed` | Velocidad |
| `xway` | Autopista |
| `lane` | Carril |
| `direction` | Dirección |
| `segment` | Segmento |
| `position` | Posición |
| `qid` | Identificador de consulta |
| `sinit` | Inicio del segmento |
| `send` | Fin del segmento |
| `dow` | Día de la semana |
| `tod` | Hora del día |
| `day` | Día |

Dos eventos del mismo vehículo no necesariamente son duplicados. Cada reporte de posición puede representar un estado diferente del vehículo.

La identidad inicial de un evento se define utilizando sus 15 campos originales. Por tanto, una copia exacta de un reporte se considera duplicada, aunque llegue posteriormente.

### 6.2. Parser

Archivo:

```text
src/data/parser.py
```

Ejecutar desde la raíz del proyecto:

```bash
python3 src/data/parser.py data/raw/linearroad-small.dat
```

Mostrar más eventos:

```bash
python3 src/data/parser.py data/raw/linearroad-small.dat --preview 10
```

El parser:

- Lee los registros incrementalmente.
- Valida que cada registro tenga exactamente 15 campos.
- Comprueba que todos los campos sean enteros.
- Representa los registros mediante `LinearRoadEvent`.
- No realiza deduplicación.

Primera validación:

```text
Total events: 59616
Event types: {0: 59616}
```

## 7. Inyección controlada de duplicados

Archivo:

```text
src/data/duplicate_injector.py
```

LinearRoad no proporciona etiquetas de duplicados para este experimento. Por ello, se implementó un inyector que selecciona eventos originales y genera copias controladas.

El inyector conserva el contenido de los 15 campos originales y agrega metadatos para identificar cada llegada.

### 7.1. Comando de ejecución

Desde la raíz del proyecto:

```bash
python3 -m src.data.duplicate_injector \
    --input data/raw/linearroad-small.dat \
    --output data/processed/linearroad-injected.csv \
    --duplicate-fraction 0.10 \
    --delay-seconds 10 \
    --seed 42
```

### 7.2. Parámetros

| Parámetro | Descripción | Valor por defecto |
|---|---|---:|
| `--input` | Archivo original de LinearRoad | Obligatorio |
| `--output` | Archivo de salida | Obligatorio |
| `--duplicate-fraction` | Fracción de eventos originales seleccionados para duplicación | 0.10 |
| `--delay-seconds` | Retraso aplicado a cada copia | 10 |
| `--seed` | Semilla aleatoria para reproducibilidad | 42 |

### 7.3. ¿Cómo se seleccionan los duplicados?

El programa selecciona aleatoriamente una cantidad exacta de eventos originales, sin reemplazo.

La cantidad se calcula mediante:

\[
D = \lfloor N \cdot p \rfloor
\]

Donde:

- \(N\): cantidad de eventos originales.
- \(p\): fracción de eventos que se desea duplicar.
- \(D\): cantidad de duplicados que se inyectarán.

Por ejemplo, para la primera traza:

\[
N = 59616
\]

\[
p = 0.10
\]

\[
D = \lfloor 59616 \cdot 0.10 \rfloor = 5961
\]

Cada evento seleccionado recibe exactamente una copia. No se generan copias adicionales de duplicados.

La semilla aleatoria permite reproducir la misma selección de eventos al utilizar los mismos datos y parámetros.

### 7.4. ¿Cómo se generan los retrasos?

Actualmente se utiliza un **retraso constante**.

El evento original mantiene su tiempo de generación:

\[
arrival\_time_{original} = event\_time
\]

La copia se programa para llegar después:

\[
arrival\_time_{duplicate}
=
event\_time + delay
\]

Por ejemplo, con `--delay-seconds 10`:

| Evento | Tiempo original | Tiempo de llegada | Etiqueta |
|---|---:|---:|---|
| A original | 20 | 20 | Nuevo |
| B original | 21 | 21 | Nuevo |
| A copia | 20 | 30 | Duplicado |

La copia conserva exactamente los 15 campos del evento original. Únicamente cambia su tiempo de llegada en los metadatos experimentales.

El campo `event_time` representa el tiempo original del evento, mientras que `arrival_time` representa cuándo llega al sistema de deduplicación.

**Importante:** el retraso actual es determinista y fijo. Todavía no se implementan distribuciones aleatorias de retrasos.

En futuras versiones se podrán incorporar:

- Retraso constante.
- Retraso uniforme.
- Retraso de cola larga.
- Distribuciones configurables para simular duplicados tardíos.

### 7.5. Metadatos de la traza resultante

El archivo de salida contiene los 15 campos originales y seis metadatos adicionales:

| Campo | Descripción |
|---|---|
| `arrival_id` | Identificador único de cada llegada |
| `arrival_time` | Tiempo de llegada al sistema |
| `source_event_id` | Identificador del evento original |
| `is_duplicate` | `0` si es original, `1` si es duplicado |
| `duplicate_of` | Identificador del evento original copiado |
| `source_line` | Línea de origen en el archivo original |

Los algoritmos recibirán exclusivamente los 15 campos originales. Los metadatos serán utilizados por el evaluador para conocer el ground truth y calcular las métricas.

### 7.6. Archivos generados

La ejecución produce:

```text
data/
├── raw/
│   └── linearroad-small.dat
│
└── processed/
    ├── linearroad-injected.csv
    └── linearroad-injected.json
```

El archivo JSON contiene un manifiesto con los parámetros y cantidades utilizados para generar la traza.

### 7.7. Verificar la traza

```bash
wc -l data/processed/linearroad-injected.csv

head -n 5 data/processed/linearroad-injected.csv

cat data/processed/linearroad-injected.json
```

Primera ejecución de prueba:

| Métrica | Resultado |
|---|---:|
| Eventos originales | 59.616 |
| Duplicados inyectados | 5.961 |
| Total de llegadas | 65.577 |
| Fracción de duplicados respecto a originales | 9,9989% |
| Fracción de duplicados respecto al flujo final | 9,0901% |
| Retraso aplicado | 10 segundos |
| Semilla | 42 |

La fracción de duplicados respecto al flujo final se calcula como:

\[
\frac{D}{N+D}
\]

Por eso, inyectar duplicados equivalentes al 10% de los originales no significa que el 10% del flujo final esté compuesto por duplicados.

## 8. Métricas de evaluación previstas

| Métrica | Descripción |
|---|---|
| Duplicate coverage | Proporción de duplicados reales correctamente detectados |
| False Positive Rate (FPR) | Proporción de eventos nuevos incorrectamente descartados como duplicados |
| Memory usage | Memoria utilizada por la estructura y el mecanismo de adaptación |
| Throughput | Cantidad de eventos procesados por segundo |
| Processing latency | Latencia de procesamiento, incluyendo promedio y percentiles |

Se distinguirá entre la cobertura de duplicados dentro de la ventana de retención y la cobertura global respecto a todos los duplicados inyectados.

El baseline exacto utilizará un conjunto de identificadores almacenados para detectar duplicados sin errores probabilísticos.

## 9. Estado del desarrollo

- [x] Creación del repositorio principal.
- [x] Incorporación del repositorio LinearRoad.
- [x] Corrección local de la clase principal configurada en Maven.
- [x] Compilación del generador.
- [x] Primera generación de datos de prueba.
- [x] Implementación del parser de eventos.
- [x] Validación del formato de los registros.
- [x] Implementación del inyector de duplicados.
- [x] Generación de una traza con duplicados controlados.
- [ ] Implementación del baseline exacto.
- [ ] Implementación del evaluador y cálculo de métricas.
- [ ] Integración de los algoritmos de deduplicación.
- [ ] Implementación de escenarios de carga variables.
- [ ] Ejecución de experimentos comparativos.
- [ ] Análisis y visualización de resultados.

## 10. Referencias

- [LinearRoad Benchmark](https://github.com/antonis-papaioannou/linearRoad)
- [Time-limited Bloom Filter (TLBF)](https://github.com/RedisBloom/RedisBloom/tree/AgePartitionedBF)
- [BoomFilters](https://github.com/tylertreat/BoomFilters)
- [BSBF, BSBFSD y RLBSBF](https://github.com/jparkie/PDD)
- [Age-Partitioned Bloom Filters](https://github.com/CrowdStrike/apbf)