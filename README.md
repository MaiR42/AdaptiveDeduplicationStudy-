# Adaptive Deduplication Study

## 1. Description

Experimental framework for evaluating deduplication algorithms over streaming events.

The project compares exact and approximate deduplication algorithms under controlled workloads. The evaluation focuses on duplicate-detection quality, memory consumption, and processing performance.

The [LinearRoad benchmark](https://github.com/antonis-papaioannou/linearRoad) is used to generate the original event stream. A custom duplicate injector creates labeled duplicate deliveries, while the benchmark evaluates each algorithm against a common ground truth.

The current implementation includes an exact baseline, Time-Limited Bloom Filter (TLBF), algorithms from PDD, and several Bloom filters from BoomFilters.

## 2. Project Structure

```text
AdaptiveDeduplicationStudy-/
│
├── external/
│   ├── linearRoad/             # LinearRoad generator (Git submodule)
│   ├── PDD/                    # PDD algorithms (Git submodule/fork)
│   └── TLBF/                   # RedisBloom with TLBF modifications (Git submodule/fork)
│
├── data/
│   ├── raw/                    # Original LinearRoad traces
│   └── processed/              # Traces with injected duplicates
│
├── scenarios/                 # Scenario definitions (where applicable)
├── go_bridge/                  # Go bridge for BoomFilters
├── java_bridge/                # Java bridge for PDD
│
├── src/
│   ├── data/
│   │   ├── parser.py
│   │   └── duplicate_injector.py
│   │
│   ├── adapters/
│   │   ├── base.py              # Common algorithm interface
│   │   └── registry.py          # Algorithm registration and creation
│   │
│   ├── algorithms/
│   │   ├── pdd_adapter.py
│   │   ├── tlbf_adapter.py
│   │   └── boomfilters_adapter.py
│   │
│   ├── benchmark/
│   │   ├── runner.py            # Single benchmark run
│   │   ├── metrics.py           # Evaluation metrics
│   │   └── repeated_runner.py   # Repeated experiments and aggregation
│   │
│   └── baselines/
│       └── exact_dedup.py       # Exact deduplication baseline
│
├── results/
│   ├── raw/                     # Individual benchmark outputs
│   ├── summary/                 # Summary tables
│   ├── plots/                   # Generated visualizations
│   └── experiments/             # Repeated experiment outputs
│
├── Makefile                     # Environment setup and build automation
├── requirements.txt
├── .gitmodules
└── README.md
```

Generated build directories, virtual environments, and experiment results may not be present in a fresh clone. They are created locally when required.

## 3. Implemented Algorithms

The benchmark currently registers the following algorithm identifiers:

| Algorithm identifier | Algorithm | Implementation |
|---|---|---|
| `exact` | Exact deduplication baseline | Python `set` |
| `tlbf` | Time-Limited Bloom Filter | Modified RedisBloom module |
| `bsbf` | BSBF | PDD |
| `bsbfsd` | BSBFSD | PDD |
| `rlbsbf` | RLBSBF | PDD |
| `boom_scalable` | Scalable Bloom Filter | BoomFilters |
| `boom_stable` | Stable Bloom Filter | BoomFilters |
| `boom_inverse` | Inverse Bloom Filter | BoomFilters |
| `boom_counting` | Counting Bloom Filter | BoomFilters |
| `boom_classic` | Classic Bloom Filter | BoomFilters |

The BoomFilters bridge uses a conditional insertion policy: it queries the filter with `Test()` and calls `Add()` only when the event is not recognized as already present. Cuckoo Filter is not currently included in the benchmark.

## 4. Requirements

The complete project setup is intended for Ubuntu Linux.

Required system tools:

- Git
- Python 3, `venv`, and `pip`
- Go (the integration was tested with Go 1.27.5)
- Java JDK 8 (required to build PDD)
- Redis Server and Redis CLI (the TLBF integration was tested with Redis 7.0.15)
- Make and GCC/build tools (required to compile RedisBloom)

Maven is additionally required only when rebuilding the LinearRoad generator.

### 4.1. Installing system dependencies

Install the common Ubuntu packages:

```bash
sudo apt update
sudo apt install git python3 python3-venv python3-pip \
    build-essential make redis-server redis-tools software-properties-common
```

Install Go:

```bash
sudo snap install go --classic
```

Install Java 8:

```bash
sudo add-apt-repository universe
sudo apt update
sudo apt install openjdk-8-jdk
```

If you need to rebuild the LinearRoad generator, also install Maven:

```bash
sudo apt install maven
```

The versions used during integration testing were Go 1.27.5, Java 8, and Redis 7.0.15. Redis must be compatible with the RedisBloom module included in the TLBF submodule.

## 5. Project Setup

### 5.1. Clone the repository

Clone the main repository together with its submodules:

```bash
git clone --recurse-submodules https://github.com/MaiR42/AdaptiveDeduplicationStudy-
cd AdaptiveDeduplicationStudy-
```

If the repository was cloned without its submodules, initialize them from the project root:

```bash
git submodule update --init --recursive
```

The submodules provide the specific PDD, TLBF/RedisBloom, and LinearRoad code used by the project.

### 5.2. Check dependencies and build the project

From the project root, run:

```bash
make check
make setup
```

`make setup` runs the dependency checks and automates the project preparation. It initializes the submodules, creates the Python virtual environment, installs the Python requirements, and builds the required bridges and native components:

- PDD and its Java bridge, using Java 8.
- BoomFilters Go bridge.
- TLBF RedisBloom module.

The setup process creates the `.venv` environment. Activate it before running Python commands:

```bash
source .venv/bin/activate
```

`make check` may also be run independently to diagnose missing system dependencies. Since `make setup` already performs the checks, running `make check` first is optional.

### 5.3. Redis service for TLBF

Redis is required only when running the `tlbf` algorithm. Start the project's Redis instance from the project root:

```bash
make redis-start
```

The Makefile starts Redis on port `6380` and loads the project's compiled RedisBloom module. To verify that Redis is responding and the module is loaded:

```bash
redis-cli -p 6380 ping
redis-cli -p 6380 MODULE LIST
```

Stop the instance when TLBF experiments are finished:

```bash
make redis-stop
```

The other algorithms do not require this Redis service. Do not start or stop Redis manually when using the Makefile workflow.

### 5.4. Useful command-line help

The benchmark runners expose their available options through `--help`:

```bash
python -m src.benchmark.runner --help
python -m src.benchmark.repeated_runner --help
python -m src.data.duplicate_injector --help
```

The Makefile is used for environment preparation and Redis lifecycle management. Experiments themselves are executed through the Python runners.

## 6. Generating Data with LinearRoad

A pre-generated trace is available at `data/raw/linearroad-small.dat`. This section is only needed when creating a new original trace.

The LinearRoad generator is located at:

```text
external/linearRoad/generator/
```

### 6.1. Initial configuration

Enter the generator directory:

```bash
cd external/linearRoad/generator
```

The repository contains a mismatch between the main class configured in Maven and the actual package declared in the source code.

The configured class is:

```text
linearroad_generator_v2.Main
```

The actual class is:

```text
lr_generator.Main
```

Apply the local correction:

```bash
sed -i 's/linearroad_generator_v2.Main/lr_generator.Main/' pom.xml
```

Verify the change and compile the generator:

```bash
grep -n mainClass pom.xml
mvn clean package
```

**Note:** This correction is local to the LinearRoad submodule. It does not modify the upstream LinearRoad repository.

### 6.2. Running a simulation

Return to the project root:

```bash
cd ../../..
```

Create the output directory and remove any previous trace because the generator appends data to its output file:

```bash
mkdir -p data/raw
rm -f data/raw/linearroad-small.dat
```

Run a small test simulation:

```bash
cd external/linearRoad/generator
mvn exec:java -Dexec.args="-x 1 -d 300 -v 200 -s -f ../../../data/raw/linearroad-small.dat"
cd ../../..
```

Parameters:

| Parameter | Description |
|---|---|
| `-x 1` | One expressway |
| `-d 300` | Requested simulation duration |
| `-v 200` | Vehicles per expressway |
| `-s` | Simulation mode |
| `-f` | Output file |

The test uses `-v 200` because smaller values can cause an integer division error during vehicle initialization. The generator reports a duration of 301 seconds when using `-d 300`.

The generator's reference configuration documented in the research draft is one expressway, 1,000 vehicles, and 3,600 seconds. The small command above is a test configuration and should not be confused with that reference configuration.

### 6.3. Customizing the LinearRoad workload

The number of generated events is not specified directly. Instead, the workload size can be adjusted through the simulation parameters. The actual number of records depends on the selected configuration, so generate a trace and inspect its line count to determine the resulting workload.

The main parameters are:

| Parameter | Description | Effect |
|---|---|---|
| `-x` | Number of expressways (XWays) | Changes the number of expressways simulated. |
| `-v` | Vehicles per expressway | Changes the number of vehicles generating position reports. |
| `-d` | Requested simulation duration, in seconds | Changes how long the simulation runs and therefore the number of generated reports. |
| `-s` | Simulation mode | Enables the simulation mode used by this project. |
| `-f` | Output file | Specifies where the generated trace is written. |

To create a different workload, run the generator from its directory. For example, the following command requests one expressway, 500 vehicles, and a 600-second simulation:

```bash
mkdir -p data/raw
rm -f data/raw/linearroad-medium.dat
cd external/linearRoad/generator
mvn exec:java -Dexec.args="-x 1 -d 600 -v 500 -s -f ../../../data/raw/linearroad-medium.dat"
cd ../../..
```

Check how many events were generated:

```bash
wc -l data/raw/linearroad-medium.dat
```

To generate a larger workload, increase `-v`, `-d`, or `-x` and write the result to a separate file. The research draft's reference configuration is one expressway, 1,000 vehicles, and 3,600 seconds; it is a reference configuration, not a guarantee of a particular event count.

**Important:** The generator appends records to the output file. Remove the target file before regenerating a trace with the same name, as shown above. Otherwise, records from multiple simulations will be combined.

There is no direct option to request an exact number of events. To approach a desired trace size, adjust the simulation parameters, regenerate the trace, and inspect the line count with `wc -l`. In the initial test configuration, `-v 200` was used because smaller values caused an integer-division error during vehicle initialization.

After generating a custom trace, pass its path to the benchmark's `--input` argument. For example:

```bash
python -m src.benchmark.repeated_runner \
    --input data/raw/linearroad-medium.dat \
    --repetitions 10 \
    --seed 42 \
    --algorithm-seed 1000 \
    --duplicate-fraction 0.10 \
    --delay-seconds 10 \
    --algorithm boom_scalable \
    --output-dir results/experiments/boom-scalable-medium
```

When comparing algorithms, use the same original trace and duplicate-injection parameters for every algorithm. This ensures that differences in results are not caused by evaluating different workloads.

### 6.4. Checking the generated data

From the project root:

```bash
ls -lh data/raw/
wc -l data/raw/linearroad-small.dat
head -n 20 data/raw/linearroad-small.dat
```

The initial test trace used by the project contains:

- 59,616 position reports.
- Approximately 2.5 MB.
- CSV records with 15 integer fields.
- Event type `0` (position report).

## 7. Event Processing

### 7.1. Event format and identity

LinearRoad records contain 15 fields:

| Field | Description |
|---|---|
| `type` | Event type |
| `time` | Event generation time |
| `vid` | Vehicle identifier |
| `speed` | Vehicle speed |
| `xway` | Expressway identifier |
| `lane` | Lane |
| `direction` | Travel direction |
| `segment` | Road segment |
| `position` | Vehicle position |
| `qid` | Query identifier |
| `sinit` | Segment start |
| `send` | Segment end |
| `dow` | Day of week |
| `tod` | Time of day |
| `day` | Day |

Two reports from the same vehicle are not necessarily duplicates. Each position report can represent a different state of the vehicle.

The current event identity is the tuple containing all 15 original fields. Therefore, an exact copy of a report is considered a duplicate, even when it arrives later. The simulated `arrival_time` is supplied separately and is not part of the event identity.

### 7.2. Parser

File:

```text
src/data/parser.py
```

Run from the project root:

```bash
python3 src/data/parser.py data/raw/linearroad-small.dat
```

To display more events:

```bash
python3 src/data/parser.py data/raw/linearroad-small.dat --preview 10
```

The parser:

- Reads records incrementally.
- Validates that each record contains exactly 15 fields.
- Checks that all fields are integers.
- Represents records using `LinearRoadEvent`.
- Does not perform deduplication.

Initial validation of the reference test trace:

```text
Total events: 59616
Event types: {0: 59616}
```

### 7.3. Original trace audit

Before injecting duplicates, the original trace is checked for repeated event identities. The audit uses all 15 original fields as the identity key.

Initial audit:

| Metric | Result |
|---|---:|
| Total events | 59,616 |
| Distinct events | 59,616 |
| Repeated event identities | 0 |
| Additional repeated occurrences | 0 |

This confirms that the initial trace contains no repeated event identities under the selected definition.

## 8. Controlled Duplicate Injection

File:

```text
src/data/duplicate_injector.py
```

LinearRoad does not provide duplicate labels for this experiment. A custom injector selects original events and generates controlled copies. Each copy preserves all 15 original event fields and receives separate arrival and ground-truth metadata.

### 8.1. Execution command

From the project root:

```bash
python -m src.data.duplicate_injector \
    --input data/raw/linearroad-small.dat \
    --output data/processed/linearroad-injected.csv \
    --duplicate-fraction 0.10 \
    --delay-seconds 10 \
    --seed 42
```

### 8.2. Parameters

| Parameter | Description | Default |
|---|---|---:|
| `--input` | Original LinearRoad trace | Required |
| `--output` | Generated output trace | Required |
| `--duplicate-fraction` | Fraction of original events selected for duplication | `0.10` |
| `--delay-seconds` | Constant delay applied to each duplicate | `10` |
| `--seed` | Random seed for reproducibility | `42` |

### 8.3. Duplicate selection

The injector randomly selects an exact number of original events without replacement. The number of duplicates is calculated as:

\[
D = \lfloor N \cdot p \rfloor
\]

where:

- \(N\) is the number of original events.
- \(p\) is the fraction of original events selected for duplication.
- \(D\) is the number of injected duplicates.

For the initial trace:

\[
N = 59616, \qquad p = 0.10
\]

\[
D = \lfloor 59616 \cdot 0.10 \rfloor = 5961
\]

Each selected event receives exactly one copy. Injected duplicates are not duplicated again. The random seed makes the selection reproducible when the same input and parameters are used.

### 8.4. Duplicate delays

The current implementation uses a **constant delay**. The original event retains its generation time, while the duplicate is scheduled to arrive later:

\[
arrival\_time_{original} = event\_time
\]

\[
arrival\_time_{duplicate} = event\_time + delay
\]

Example with `--delay-seconds 10`:

| Event | Original event time | Arrival time | Label |
|---|---:|---:|---|
| A original | 20 | 20 | New |
| B original | 21 | 21 | New |
| A duplicate | 20 | 30 | Duplicate |

Two time concepts are distinguished:

- `event_time`: original generation time contained in the event.
- `arrival_time`: time at which the event reaches the deduplication system.

**Important:** Delay is currently deterministic and fixed for a given run. Uniform, long-tailed, and other random delay distributions have not been implemented in the injector.

### 8.5. Output metadata

The generated trace contains the 15 original fields plus metadata fields used by the benchmark, including:

| Field | Description |
|---|---|
| `arrival_id` | Unique identifier for each arrival |
| `arrival_time` | Arrival time at the system |
| `source_event_id` | Identifier of the original event |
| `is_duplicate` | `0` for original, `1` for injected duplicate |
| `duplicate_of` | Identifier of the original event being copied |
| `source_line` | Original input file line number |

The algorithms receive only the 15 original event fields and the simulated arrival time. Ground-truth labels and other evaluation metadata are not exposed to the algorithms.

### 8.6. Generated files and verification

The injection process produces files such as:

```text
data/
├── raw/
│   └── linearroad-small.dat
└── processed/
    ├── linearroad-injected.csv
    └── linearroad-injected.json
```

The JSON manifest records the input and output files, event and duplicate counts, delay, seed, and identity fields.

Verify the generated trace:

```bash
wc -l data/processed/linearroad-injected.csv
head -n 5 data/processed/linearroad-injected.csv
cat data/processed/linearroad-injected.json
```

Initial injection results:

| Metric | Result |
|---|---:|
| Original events | 59,616 |
| Injected duplicates | 5,961 |
| Total arrivals | 65,577 |
| Duplicates / original events | 9.9989% |
| Duplicates / total arrivals | 9.0901% |
| Applied delay | 10 seconds |
| Random seed | 42 |

The duplicate fraction is defined relative to the original events. The fraction of duplicates in the final stream is:

\[
\frac{D}{N+D}
\]

Thus, selecting 10% of original events for duplication results in approximately 9.09% duplicate deliveries in the final stream.

## 9. Common Deduplication Interface

Files:

```text
src/adapters/base.py
src/adapters/registry.py
```

A common interface standardizes how deduplication algorithms interact with the benchmark.

| Method | Responsibility |
|---|---|
| `process(event_key, arrival_time)` | Process an event and classify it as new or duplicate |
| `reset()` | Reset the internal state before a new run |
| `memory_usage_bytes()` | Report estimated memory usage, when measurable |
| `get_stats()` | Return optional algorithm-specific statistics |

The common return convention is:

- `True`: the event was classified as a duplicate.
- `False`: the event was classified as new.

The event key consists of the 15 original LinearRoad fields. Arrival time is supplied separately because temporal algorithms may require it.

Algorithms do not receive ground-truth labels such as `is_duplicate` or `duplicate_of`. Each benchmark repetition creates a fresh algorithm instance so that state from previous runs does not affect subsequent results.

### 9.1. Algorithm registry

The registry instantiates an algorithm by its identifier. The currently registered identifiers are:

```text
exact
tlbf
bsbf
bsbfsd
rlbsbf
boom_scalable
boom_stable
boom_inverse
boom_counting
boom_classic
```

Example:

```python
from src.adapters.registry import create_algorithm

algorithm = create_algorithm("exact", seed=1000)
```

## 10. Running Benchmarks

The benchmark provides two execution modes:

- The **single runner** processes an already-injected trace.
- The **repeated runner** receives the original trace and creates a new duplicate-injection realization for each repetition.

### 10.1. Single benchmark run

File:

```text
src/benchmark/runner.py
```

The single runner expects a trace that already contains injected duplicates. Example using Classic Bloom Filter:

```bash
python -m src.benchmark.runner \
    --input data/processed/linearroad-injected.csv \
    --algorithm boom_classic \
    --algorithm-seed 42 \
    --output-json results/raw/classic-test.json \
    --output-csv results/raw/classic-test.csv
```

The output includes the confusion matrix, classification metrics, processing performance, memory estimates, and algorithm-specific statistics when available.

### 10.2. Repeated benchmark experiments

File:

```text
src/benchmark/repeated_runner.py
```

The repeated runner is used for repeated experimental evaluation. It receives the original trace and creates an injected trace for each repetition. Therefore, use `data/raw/linearroad-small.dat`, not an already-injected trace.

Example: ten repetitions of Scalable Bloom Filter.

```bash
python -m src.benchmark.repeated_runner \
    --input data/raw/linearroad-small.dat \
    --repetitions 10 \
    --seed 42 \
    --algorithm-seed 1000 \
    --duplicate-fraction 0.10 \
    --delay-seconds 10 \
    --algorithm boom_scalable \
    --output-dir results/experiments/boom-scalable-10-repetitions
```

The output directory must be new or empty. The runner does not overwrite a non-empty directory, in order to protect previous results. Use a different directory name for a new execution; do not delete previous results unless they are no longer needed.

### 10.3. Repeated runner parameters

| Parameter | Description | Example |
|---|---|---|
| `--input` | Original LinearRoad trace | `data/raw/linearroad-small.dat` |
| `--repetitions` | Number of repetitions | `10` |
| `--seed` | Base seed for duplicate injection | `42` |
| `--algorithm-seed` | Base seed for algorithm randomness | `1000` |
| `--duplicate-fraction` | Fraction of original events selected for duplication | `0.10` |
| `--delay-seconds` | Constant duplicate arrival delay | `10` |
| `--algorithm` | Algorithm identifier | `boom_scalable` |
| `--output-dir` | Directory for experiment results | `results/experiments/...` |
| `--keep-traces` | Retain generated traces instead of deleting temporary files | Flag |

Available algorithm identifiers:

```text
exact, tlbf, bsbf, bsbfsd, rlbsbf,
boom_scalable, boom_stable, boom_inverse, boom_counting, boom_classic
```

Change `--algorithm` to evaluate another algorithm, and use a different `--output-dir` for each experiment. The same workload parameters and trace seed sequence should be used when comparing algorithms.

### 10.4. Seed management and reproducibility

Two independent seed sequences are used:

- **Trace seed:** controls which original events are selected for duplication.
- **Algorithm seed:** controls internal random decisions made by an algorithm, when applicable.

For example, with:

```text
--repetitions 3
--seed 42
--algorithm-seed 1000
```

the seeds are:

| Repetition | Trace seed | Algorithm seed |
|---:|---:|---:|
| 1 | 42 | 1000 |
| 2 | 43 | 1001 |
| 3 | 44 | 1002 |

For each repetition:

1. A new duplicate-injection realization is generated.
2. A fresh algorithm instance is created.
3. The algorithm processes the generated trace.
4. Individual metrics are recorded.
5. Results are saved before the next repetition.

All algorithms should be evaluated using the same original trace and duplicate-injection configurations. The same trace seed sequence, repetition count, duplicate fraction, and delay produce equivalent injection realizations. Trace hashes are recorded to verify input equivalence. Algorithm seeds are recorded separately.

**Important:** Repetitions are different duplicate-injection realizations derived from the same original LinearRoad trace. They are not independent traffic simulations.

### 10.5. Generated results

A repeated experiment produces a directory with the following general structure:

```text
results/experiments/<experiment-name>/
├── runs/
│   ├── repetition_001.json
│   ├── repetition_001.csv
│   └── ...
├── manifests/
│   ├── repetition_001.json
│   └── ...
├── repetitions.csv
├── summary.csv
└── summary.json
```

Generated traces are deleted after each repetition by default to reduce disk usage. Add the following flag to retain them:

```bash
--keep-traces
```

The output files contain individual results, experiment configuration, seeds, trace hashes, and aggregated summaries.

## 11. Evaluation Metrics

The benchmark evaluates deduplication quality, processing performance, and memory consumption. Classification metrics are calculated against the full ground-truth labels generated by the duplicate injector.

### 11.1. Deduplication quality

The positive class represents duplicate deliveries.

| Count | Meaning |
|---|---|
| True Positive (TP) | Duplicate delivery correctly identified as a duplicate |
| False Positive (FP) | Original event incorrectly classified as a duplicate |
| True Negative (TN) | Original event correctly classified as new |
| False Negative (FN) | Duplicate delivery incorrectly accepted as new |

The confusion matrix is:

| | Actual duplicate | Actual original |
|---|---|---|
| Predicted duplicate | True Positive (TP) | False Positive (FP) |
| Predicted new | False Negative (FN) | True Negative (TN) |

The benchmark calculates:

| Metric | Formula | Description |
|---|---|---|
| Duplicate Coverage | `TP / (TP + FN)` | Fraction of ground-truth duplicate deliveries correctly detected. This is recall for the duplicate class. |
| False Positive Rate (FPR) | `FP / (FP + TN)` | Fraction of original events incorrectly classified as duplicates. |
| False Negative Rate (FNR) | `FN / (TP + FN)` | Fraction of duplicate deliveries that were not detected. |
| Precision | `TP / (TP + FP)` | Fraction of duplicate predictions that are correct. |
| Accuracy | `(TP + TN) / (TP + FP + TN + FN)` | Fraction of all classifications that are correct. |

### 11.2. Processing performance

| Metric | Description |
|---|---|
| Throughput | End-to-end events processed per second, including CSV reading and parsing. |
| Algorithm Throughput | Events processed per second based on accumulated algorithm operation time. |
| Elapsed Time | Total benchmark execution time. |
| Algorithm Processing Time | Time attributed to algorithm operations. |
| Average Latency | Average time for an algorithm operation. |
| P50 Latency | Median algorithm operation latency. |
| P95 Latency | 95th percentile algorithm operation latency. |
| P99 Latency | 99th percentile algorithm operation latency. |

Latency is measured around each algorithm operation using a high-resolution performance timer. It excludes CSV parsing and file I/O. Throughput and algorithm throughput use different timing scopes and should not be treated as interchangeable.

### 11.3. Memory and algorithm-specific statistics

| Metric | Description |
|---|---|
| Estimated Structure Memory | Implementation-dependent estimate of memory used by the deduplication structure and its retained event keys, when measurable. |
| Serialized State Size | Size of the serialized algorithm state, when supported and reported by the implementation. |
| Algorithm-specific statistics | Additional counters exposed by an algorithm, such as query counts, accepted new events, or capacity. |

Memory measurements are implementation-dependent. For example, the BoomFilters adapter estimates additional live Go heap allocation; this is not equivalent to total process memory (RSS) or exact physical memory usage. Serialized state size is reported separately and must not be interpreted as runtime memory consumption. Some algorithms do not expose every statistic, so unavailable values may be reported as `N/A` or omitted.

### 11.4. Aggregation across repetitions

For each metric with available values, the repeated runner reports:

- Arithmetic mean.
- Sample standard deviation.
- Median.
- Minimum.
- Maximum.

The sample standard deviation uses \(n-1\) in its denominator. When only one repetition is executed, sample standard deviation is unavailable. Aggregation is performed independently for each metric.

## 12. Experimental Scenarios

The research design identifies four workload dimensions for controlled evaluation:

| Parameter | Description | Current implementation status |
|---|---|---|
| Event rate | Published deliveries per second; fixed or variable. | Not currently exposed as a repeated-runner parameter. Requires workload/replay configuration. |
| Duplicate rate | Fraction of original events selected for duplication. | Supported through `--duplicate-fraction`. |
| Duplicate delay | Elapsed time between an original delivery and its copy. | Supported as a constant delay through `--delay-seconds`. Random delay distributions are not implemented yet. |
| Injection pattern | Scattered duplicates or bursts. | Current injector randomly selects original events; configurable burst injection is future work. |

The planned scenarios include short duplicate delays, late duplicates, increases and decreases in event arrival rate, duplicate bursts, memory constraints, and combinations of changing workloads. These are research scenarios; not all are currently implemented by the command-line tools.

Future workload experiments should distinguish query frequency from membership likelihood rather than attributing their effects solely to event arrival rate. Results should be interpreted with respect to both each algorithm's retained window and the full injected duplicate ground truth.

## 13. References

- [LinearRoad benchmark](https://github.com/antonis-papaioannou/linearRoad)
- [TLBF / modified RedisBloom fork](https://github.com/MaiR42/RedisBloom/tree/AgePartitionedBF)
- [BoomFilters](https://github.com/tylertreat/BoomFilters)
- [PDD fork: BSBF, BSBFSD, and RLBSBF](https://github.com/MaiR42/PDD)
- [Age-Partitioned Bloom Filters](https://github.com/CrowdStrike/apbf)

## Adaptive retention study (extension)

This extension adds the components needed for the adaptive-retention
evaluation of the paper.

**TLBF fork (`external/TLBF`)**
- `APBF.SETSPAN key span_ms`: changes the retention interval of a TIME
  filter at runtime (used by the adaptive controller).
- `targetGenerationSize` guards `tbs == 0` (several shifts in the same
  millisecond), which previously caused a division by zero under bursts.

**Scenarios and injector**
- `scenarios/S1.json` ... `S7.json` define each test scenario
  (rate profile, delay model, pattern). The injector accepts
  `--scenario`; `--delay-seconds` keeps the original fixed-delay mode and
  reproduces the previous traces exactly.
- Arrival times are simulated ingestion times in **microseconds**
  (`"arrival_time_unit": "us"` in the manifest). Older traces in seconds
  are detected automatically by the runner.
- Delay models: `constant`, `exponential`, `mixture` (late arrivals),
  `drift` (mean changes at a point), `episode` (transient rise).

**New algorithms**
- `exact_ttl`: exact set with fixed time-to-live (`--window-seconds`).
- `tlbf_adaptive`: TLBF + controller that sets W from observed duplicate
  delays (sampled exact monitor) and an optional memory budget. See the
  module docstring and `--help` for all parameters.
- `tlbf` now accepts `--window-seconds` (fractional values allowed).

**New measurements**
- CPU: client CPU inside `process()` and Redis server CPU (TLBF).
- `mean_memory_bytes` (steady state, preferred), `peak_memory_bytes`.
- Per-run time series (`runs/repetition_XXX_timeseries.csv`): W, memory,
  interval and cumulative coverage every `--timeseries-interval` seconds.

**Running**
```bash
make test                          # injector tests
make redis-start
bash scripts/run_ablation.sh 10    # S1-S7 x configurations, 10 reps
python -m scripts.plot_results --root results/ablation
```
Single run example:
```bash
python -m src.benchmark.repeated_runner --input data/raw/linearroad-small.dat \
  --repetitions 10 --scenario scenarios/S6.json --algorithm tlbf_adaptive \
  --output-dir results/ablation/S6/tlbf-adaptive
```
