# Adaptive Deduplication Study

## 1. Description

Experimental study of adaptive deduplication algorithms for streaming events.

The objective is to compare different algorithms under changing workload scenarios, evaluating their duplicate detection capabilities, memory consumption, and processing performance.

The [LinearRoad benchmark](https://github.com/antonis-papaioannou/linearRoad) is used to generate the original event streams.

The experimental framework introduces controlled duplicates into these streams and evaluates different deduplication algorithms using a common ground truth and benchmarking infrastructure.

## 2. Project Structure

```text
AdaptiveDeduplicationStudy-/
│
├── external/
│   └── linearRoad/       # LinearRoad generator (Git submodule)
│
├── data/
│   ├── raw/              # Original generated traces
│   └── processed/        # Traces with injected duplicates
│
├── scenarios/            # Experimental scenario configurations
│
├── src/
│   ├── data/
│   │   ├── parser.py
│   │   └── duplicate_injector.py
│   │
│   ├── adapters/
│   │   ├── base.py       # Common algorithm interface
│   │   └── registry.py   # Algorithm registration and creation
│   │
│   ├── benchmark/
│   │   ├── runner.py
│   │   ├── metrics.py
│   │   └── repeated_runner.py
│   │
│   └── baselines/
│       └── exact_dedup.py
│
├── results/
│   ├── raw/              # Individual benchmark results
│   ├── summary/          # Summary tables
│   ├── plots/            # Generated visualizations
│   └── experiments/      # Repeated experiment outputs
│
├── .gitignore
└── README.md
```

## 3. Requirements

- Git
- Java
- Maven
- Python 3

The current data processing and benchmarking modules use only the Python standard library.

## 4. Project Setup

Clone the main repository and its submodules:

```bash
git clone --recurse-submodules https://github.com/TU_USUARIO/AdaptiveDeduplicationStudy-.git

cd AdaptiveDeduplicationStudy-
```

If the repository was cloned without initializing its submodules:

```bash
git submodule update --init --recursive
```

## 5. Generating Data with LinearRoad

The LinearRoad generator is located at:

```text
external/linearRoad/generator/
```

### 5.1. Initial configuration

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

Verify the change:

```bash
grep -n mainClass pom.xml
```

Compile the generator:

```bash
mvn clean package
```

**Note:** This correction is local to the submodule and does not modify the original LinearRoad repository.

### 5.2. Running a simulation

Return to the main project directory:

```bash
cd ../../..
```

Create the output directory:

```bash
mkdir -p data/raw
```

Enter the generator directory:

```bash
cd external/linearRoad/generator
```

Run a test simulation:

```bash
mvn exec:java -Dexec.args="-x 1 -d 300 -v 200 -s -f ../../../data/raw/linearroad-small.dat"
```

Parameters:

| Parameter | Description |
|---|---|
| `-x 1` | One expressway |
| `-d 300` | Requested simulation duration |
| `-v 200` | Vehicles per expressway |
| `-s` | Simulation mode |
| `-f` | Output file |

**Note:** The test uses `-v 200` because smaller values can cause an integer division error during vehicle initialization. The generator reports a duration of 301 seconds when using `-d 300`.

The generator appends data to the output file. Remove the previous file before generating a new trace:

```bash
rm -f ../../../data/raw/linearroad-small.dat
```

### 5.3. Checking the generated data

From the `external/linearRoad/generator` directory:

```bash
ls -lh ../../../data/raw/
wc -l ../../../data/raw/linearroad-small.dat
head -n 20 ../../../data/raw/linearroad-small.dat
```

Initial test generation:

- Position reports: 59,616.
- Approximate file size: 2.5 MB.
- Format: CSV.
- Observed event type: `0` (position report).

## 6. Event Processing

### 6.1. Event format

LinearRoad generates records with 15 fields:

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

The initial event identity is defined using all 15 original fields. Therefore, an exact copy of a report is considered a duplicate, even when it arrives later.

### 6.2. Parser

File:

```text
src/data/parser.py
```

Run from the project root:

```bash
python3 src/data/parser.py data/raw/linearroad-small.dat
```

Display more events:

```bash
python3 src/data/parser.py data/raw/linearroad-small.dat --preview 10
```

The parser:

- Reads records incrementally.
- Validates that each record contains exactly 15 fields.
- Checks that all fields are integers.
- Represents records using `LinearRoadEvent`.
- Does not perform deduplication.

Initial validation:

```text
Total events: 59616
Event types: {0: 59616}
```

### 6.3. Original trace audit

Before injecting duplicates, the original trace is checked for repeated event identities.

The audit uses the 15 original fields as the identity key.

Initial audit:

| Metric | Result |
|---|---:|
| Total events | 59,616 |
| Distinct events | 59,616 |
| Repeated event identities | 0 |
| Additional repeated occurrences | 0 |

This confirms that the initial LinearRoad trace contains no repeated event identities under the selected definition.

## 7. Controlled Duplicate Injection

File:

```text
src/data/duplicate_injector.py
```

LinearRoad does not provide duplicate labels for this experiment. Therefore, a custom injector selects original events and generates controlled copies.

The injector preserves all 15 original event fields and adds metadata to identify each arrival.

### 7.1. Execution command

From the project root:

```bash
python3 -m src.data.duplicate_injector \
    --input data/raw/linearroad-small.dat \
    --output data/processed/linearroad-injected.csv \
    --duplicate-fraction 0.10 \
    --delay-seconds 10 \
    --seed 42
```

### 7.2. Parameters

| Parameter | Description | Default |
|---|---|---:|
| `--input` | Original LinearRoad trace | Required |
| `--output` | Generated output trace | Required |
| `--duplicate-fraction` | Fraction of original events selected for duplication | 0.10 |
| `--delay-seconds` | Delay applied to each duplicate | 10 |
| `--seed` | Random seed for reproducibility | 42 |

### 7.3. Duplicate selection

The injector randomly selects an exact number of original events without replacement.

The number of duplicates is calculated as:

\[
D = \lfloor N \cdot p \rfloor
\]

Where:

- \(N\): number of original events.
- \(p\): fraction of original events selected for duplication.
- \(D\): number of injected duplicates.

For the initial trace:

\[
N = 59616,\qquad p = 0.10
\]

\[
D = \lfloor 59616 \cdot 0.10 \rfloor = 5961
\]

Each selected event receives exactly one copy. Duplicates are not duplicated again.

The random seed makes the selection reproducible when the same input and parameters are used.

### 7.4. Duplicate delays

The current implementation uses a **constant delay**.

The original event retains its generation time:

\[
arrival\_time_{original} = event\_time
\]

The duplicate is scheduled to arrive later:

\[
arrival\_time_{duplicate}
=
event\_time + delay
\]

Example with `--delay-seconds 10`:

| Event | Original event time | Arrival time | Label |
|---|---:|---:|---|
| A original | 20 | 20 | New |
| B original | 21 | 21 | New |
| A duplicate | 20 | 30 | Duplicate |

The duplicate preserves the exact 15 original event fields. Only its arrival time in the experimental metadata changes.

Two time concepts are distinguished:

- `event_time`: original generation time contained in the event.
- `arrival_time`: when the event reaches the deduplication system.

**Important:** The current delay is deterministic and fixed. Random delay distributions have not been implemented yet.

Future extensions may include constant, uniform, and long-tailed delay distributions, as well as configurable distributions for late duplicates.

### 7.5. Output metadata

The output trace contains the 15 original fields plus six additional metadata fields:

| Field | Description |
|---|---|
| `arrival_id` | Unique identifier for each arrival |
| `arrival_time` | Arrival time at the system |
| `source_event_id` | Identifier of the original event |
| `is_duplicate` | `0` for original, `1` for injected duplicate |
| `duplicate_of` | Identifier of the original event being copied |
| `source_line` | Original input file line number |

The algorithms receive only the 15 original event fields and the simulated arrival time. Ground-truth labels and other evaluation metadata are not exposed to the algorithms.

### 7.6. Generated files

The injection process produces:

```text
data/
├── raw/
│   └── linearroad-small.dat
│
└── processed/
    ├── linearroad-injected.csv
    └── linearroad-injected.json
```

The JSON manifest records the input file, output file, number of original events, number of injected duplicates, delay, seed, and identity fields.

### 7.7. Verifying the generated trace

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

The duplicate fraction relative to the final stream is calculated as:

\[
\frac{D}{N+D}
\]

Therefore, selecting 10% of original events for duplication results in approximately 9.09% duplicates in the final stream.

## 8. Common Deduplication Interface

Files:

```text
src/adapters/base.py
src/adapters/registry.py
```

A common interface is used to standardize how deduplication algorithms interact with the benchmark.

Each algorithm must implement:

| Method | Responsibility |
|---|---|
| `process(event_key, arrival_time)` | Process an event and classify it as new or duplicate |
| `reset()` | Reset the internal state before a new run |
| `memory_usage_bytes()` | Report estimated memory usage, when measurable |
| `get_stats()` | Return optional algorithm-specific statistics |

The common return convention is:

- `True`: the event was classified as a duplicate.
- `False`: the event was classified as new.

The event key consists of the 15 original LinearRoad fields. The arrival time is supplied separately because temporal filters may require it.

The algorithm does not receive ground-truth labels such as `is_duplicate` or `duplicate_of`.

### 8.1. Algorithm registry

The registry allows the benchmark to instantiate an algorithm by name.

Current registered algorithm:

```text
exact
```

Example:

```python
from src.adapters.registry import create_algorithm

algorithm = create_algorithm("exact", seed=1000)
```

Each repetition creates a fresh algorithm instance to prevent state from previous executions from affecting subsequent results.

**Note:** The common interface and registry are implemented and validated with the exact baseline. Integration of the remaining algorithms is still pending.

## 9. Exact Deduplication Baseline

File:

```text
src/baselines/exact_dedup.py
```

An exact deduplication baseline is implemented using a Python `set` to retain all distinct event identities received.

For each incoming event:

- If its identity has not been seen before, it is stored and accepted.
- If its identity is already stored, it is classified as a duplicate.

The baseline uses the 15 original event fields to identify events. It does not use `is_duplicate`, `source_event_id`, or `duplicate_of` to make decisions.

This baseline provides exact detection under the selected event identity definition, without false positives or false negatives.

It maintains the complete history and does not implement time-based expiration or a memory limit. Consequently, its memory consumption grows with the number of distinct events.

### 9.1. Running the baseline once

From the project root:

```bash
python3 -m src.benchmark.runner \
    --algorithm exact \
    --algorithm-seed 1000 \
    --input data/processed/linearroad-injected.csv
```

The benchmark produces:

```text
results/
├── raw/
│   └── exact-baseline.json
│
└── summary/
    └── exact-baseline.csv
```

## 10. Repeated Benchmark Experiments

File:

```text
src/benchmark/repeated_runner.py
```

The repeated runner executes the selected algorithm over multiple duplicate-injection realizations and automatically aggregates the results.

The number of repetitions is configurable through the command line. No fixed repetition count is imposed by the implementation.

### 10.1. Execution command

Example using three repetitions:

```bash
python3 -m src.benchmark.repeated_runner \
    --algorithm exact \
    --repetitions 3 \
    --seed 42 \
    --algorithm-seed 1000 \
    --duplicate-fraction 0.10 \
    --delay-seconds 10 \
    --output-dir results/experiments/exact_test
```

The output directory must be new or empty. Existing non-empty directories are not overwritten.

### 10.2. Parameters

| Parameter | Description |
|---|---|
| `--algorithm` | Registered algorithm to execute |
| `--repetitions` | Number of experimental repetitions; required |
| `--seed` | Base seed for duplicate injection |
| `--algorithm-seed` | Base seed for internal algorithm randomness |
| `--duplicate-fraction` | Fraction of original events selected for duplication |
| `--delay-seconds` | Duplicate arrival delay |
| `--input` | Original LinearRoad trace |
| `--output-dir` | Directory for experimental results |
| `--keep-traces` | Retain generated traces instead of deleting temporary files |

The default input is:

```text
data/raw/linearroad-small.dat
```

### 10.3. Seed management

Two independent seed sequences are used.

**Trace seed:** controls which original events are selected for duplication.

**Algorithm seed:** controls internal random decisions made by the algorithm, when applicable.

For example, with:

```text
--repetitions 3
--seed 42
--algorithm-seed 1000
```

The generated seeds are:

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
5. The results are saved before proceeding to the next repetition.

### 10.4. Experimental comparability

All algorithms must be evaluated using the same original LinearRoad trace and the same duplicate-injection configurations.

Using the same base trace seed, number of repetitions, duplicate fraction, and delay produces the same sequence of injection realizations.

SHA-256 hashes are calculated for the original trace and each generated trace. These hashes allow verification that different algorithms are evaluated against identical input traces.

For algorithms that use internal randomness, the algorithm seed sequence is also recorded separately.

**Important:** The current repetitions represent different duplicate-injection realizations derived from the same original LinearRoad trace. They are not independent traffic simulations.

### 10.5. Generated results

The repeated runner produces:

```text
results/
└── experiments/
    └── exact_test/
        │
        ├── runs/
        │   ├── repetition_001.json
        │   ├── repetition_001.csv
        │   ├── repetition_002.json
        │   ├── repetition_002.csv
        │   └── ...
        │
        ├── manifests/
        │   ├── repetition_001.json
        │   ├── repetition_002.json
        │   └── ...
        │
        ├── repetitions.csv
        ├── summary.csv
        └── summary.json
```

Individual generated traces are deleted after each repetition by default to reduce disk usage.

To retain them, add:

```bash
--keep-traces
```

### 10.6. Statistical aggregation

The repeated runner calculates the following descriptive statistics for each metric:

- Arithmetic mean.
- Sample standard deviation.
- Median.
- Minimum.
- Maximum.

The sample standard deviation uses \(n-1\) in its denominator.

When only one repetition is executed, sample standard deviation is reported as unavailable.

The aggregation is performed independently for each metric.

The main output files are:

| File | Description |
|---|---|
| `runs/` | Individual benchmark results |
| `manifests/` | Seeds, parameters and trace hashes |
| `repetitions.csv` | Consolidated individual results |
| `summary.csv` | Aggregated statistics |
| `summary.json` | Experiment configuration and complete summary |

The final number of repetitions for the research experiments has not yet been established. It will be selected during the experimental design stage.

### 10.7. Initial repeated baseline validation

The common interface and repeated runner were tested using:

- 3 repetitions.
- Original LinearRoad trace with 59,616 events.
- Duplicate fraction of 10% of original events.
- Constant duplicate delay of 10 seconds.
- Trace seeds: 42, 43 and 44.
- Algorithm seeds: 1000, 1001 and 1002.

All three executions produced the expected classification:

| Metric | Result per repetition |
|---|---:|
| Events processed | 65,577 |
| True Positives | 5,961 |
| False Positives | 0 |
| True Negatives | 59,616 |
| False Negatives | 0 |
| Duplicate coverage | 100% |
| FPR | 0% |
| FNR | 0% |

The different trace hashes confirmed that the random seeds produced different duplicate-injection realizations.

Initial throughput measurements:

| Trace seed | Throughput |
|---:|---:|
| 42 | 329,036.46 events/s |
| 43 | 321,119.02 events/s |
| 44 | 332,977.27 events/s |
| Mean | 327,710.92 events/s |

These results validate the repeated execution workflow. They are preliminary measurements from three runs and should not be treated as final comparative performance results.

## 11. Evaluation Metrics

The benchmark calculates the following classification metrics:

| Metric | Description |
|---|---|
| Duplicate coverage | Fraction of actual duplicates correctly detected |
| False Positive Rate (FPR) | Fraction of original events incorrectly classified as duplicates |
| False Negative Rate (FNR) | Fraction of actual duplicates not detected |
| Precision | Fraction of duplicate predictions that are correct |
| Accuracy | Fraction of all correct predictions |

The confusion matrix is defined as follows:

| | Actual duplicate | Actual original |
|---|---|---|
| Predicted duplicate | True Positive (TP) | False Positive (FP) |
| Predicted new | False Negative (FN) | True Negative (TN) |

The main formulas are:

\[
Duplicate\ Coverage = \frac{TP}{TP+FN}
\]

\[
FPR = \frac{FP}{FP+TN}
\]

\[
FNR = \frac{FN}{TP+FN}
\]

\[
Precision = \frac{TP}{TP+FP}
\]

\[
Accuracy = \frac{TP+TN}{N}
\]

### 11.1. Performance metrics

| Metric | Description |
|---|---|
| Throughput | End-to-end events processed per second, including CSV reading and parsing |
| Algorithm throughput | Events processed per second based on accumulated algorithm operation time |
| Average latency | Average membership lookup and insertion time |
| P50 latency | Median operation latency |
| P95 latency | 95th percentile operation latency |
| P99 latency | 99th percentile operation latency |
| Estimated structure memory | Estimated memory retained by the deduplication data structure and its event keys |

Latency is measured around each algorithm operation using a high-resolution performance timer. It excludes CSV parsing and file I/O.

Memory estimates depend on the implementation and its measurement capabilities. Total process memory (RSS) is a separate measurement and should not be confused with the memory retained by the deduplication structure.

## 12. Planned Experimental Scenarios

The algorithms will be compared using equivalent input traces and controlled experimental conditions.

Planned workload scenarios include:

1. Short duplicate delays and constant event rate.
2. Long-tailed duplicate delays.
3. Sudden increase in event arrival rate.
4. Decrease in event arrival rate.
5. Bursts of duplicate events.
6. Tight memory constraints.
7. Combined changing workloads.

Future experiments will also distinguish query frequency from membership likelihood so that their effects are not attributed solely to event arrival rate.

Memory accounting should include the deduplication structure and adaptation-related monitoring state.

Results will be interpreted with respect to both the retained window and the full injected duplicate ground truth.

## 13. Development Status

- [x] Create the main GitHub repository.
- [x] Add LinearRoad as a Git submodule.
- [x] Document the local Maven main-class correction.
- [x] Compile the LinearRoad generator.
- [x] Generate the first test trace.
- [x] Implement the LinearRoad parser.
- [x] Validate the original event format.
- [x] Audit the original trace for repeated identities.
- [x] Implement controlled duplicate injection.
- [x] Generate a trace with controlled duplicates.
- [x] Implement the exact deduplication baseline.
- [x] Implement classification and performance metrics.
- [x] Define the common algorithm interface.
- [x] Implement the algorithm registry.
- [x] Adapt the exact baseline to the common interface.
- [x] Implement configurable repeated executions.
- [x] Separate trace and algorithm random seeds.
- [x] Implement statistical aggregation.
- [x] Validate repeated baseline execution.
- [ ] Integrate TLBF.
- [ ] Integrate Scalable Bloom Filter.
- [ ] Integrate BSBF, BSBFSD and RLBSBF.
- [ ] Implement configurable delay distributions.
- [ ] Implement changing workload scenarios.
- [ ] Add memory-constrained experiments.
- [ ] Establish the final number of experimental repetitions.
- [ ] Execute comparative experiments.
- [ ] Analyze and visualize results.

## 14. References

- [LinearRoad Benchmark](https://github.com/antonis-papaioannou/linearRoad)
- [Time-limited Bloom Filter (TLBF)](https://github.com/RedisBloom/RedisBloom/tree/AgePartitionedBF)
- [BoomFilters](https://github.com/tylertreat/BoomFilters)
- [BSBF, BSBFSD and RLBSBF](https://github.com/jparkie/PDD)
- [Age-Partitioned Bloom Filters](https://github.com/CrowdStrike/apbf)