package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"math/rand"
	"os"
	"runtime"
	"strconv"
	"strings"

	boom "github.com/tylertreat/BoomFilters"
)

// Initial experimental configuration.
// These values are provisional and will be exposed as parameters
// when we connect the bridge to the Python benchmark.
const (
	targetFPP           = 0.001
	expectedItems       = 59616
	scalableInitialHint = 10000
	scalableTightening  = 0.8
	scalableInitialFPP  = targetFPP * (1.0 - scalableTightening)
	stableCells         = 100000
	inverseCapacity     = 100000
)

// testAndAddIfNew implements our conditional insertion policy:
// insert an element only when Test() does not recognize it.
func testAndAddIfNew(filter boom.Filter, data []byte) bool {
	alreadySeen := filter.Test(data)

	if !alreadySeen {
		filter.Add(data)
	}

	return alreadySeen
}

// createFilter constructs one of the supported BoomFilters.
func createFilter(name string) (boom.Filter, error) {
	switch strings.ToLower(name) {
	case "scalable":
		return boom.NewScalableBloomFilter(
			scalableInitialHint,
			scalableInitialFPP,
			scalableTightening,
		), nil

	case "stable":
		return boom.NewDefaultStableBloomFilter(
			stableCells,
			targetFPP,
		), nil

	case "inverse":
		return boom.NewInverseBloomFilter(inverseCapacity), nil

	case "counting":
		return boom.NewDefaultCountingBloomFilter(
			expectedItems,
			targetFPP,
		), nil

	case "classic":
		return boom.NewBloomFilter(
			expectedItems,
			targetFPP,
		), nil

	default:
		return nil, fmt.Errorf("unsupported algorithm: %s", name)
	}
}

// serializedStateSize calculates the size of the filter's WriteTo()
// representation. This is serialized size, not exact Go heap usage.
func serializedStateSize(filter boom.Filter) (int64, error) {
	var buffer bytes.Buffer
	var err error

	switch f := filter.(type) {
	case *boom.ScalableBloomFilter:
		_, err = f.WriteTo(&buffer)
	case *boom.StableBloomFilter:
		_, err = f.WriteTo(&buffer)
	case *boom.InverseBloomFilter:
		_, err = f.WriteTo(&buffer)
	case *boom.CountingBloomFilter:
		_, err = f.WriteTo(&buffer)
	case *boom.BloomFilter:
		_, err = f.WriteTo(&buffer)
	default:
		return 0, fmt.Errorf("cannot serialize filter type %T", filter)
	}

	if err != nil {
		return 0, err
	}

	return int64(buffer.Len()), nil
}

// collectStats returns benchmark counters and algorithm-specific metadata.
func collectStats(
	name string,
	seed int64,
	filter boom.Filter,
	queries uint64,
	newEvents uint64,
	duplicates uint64,
	baselineHeapAlloc uint64,
	scanner *bufio.Scanner,
	writer *bufio.Writer,
) (map[string]any, error) {
	// Measure live Go heap after garbage collection.
	// The baseline was captured before filter construction.
	runtime.GC()

	var currentMem runtime.MemStats
	runtime.ReadMemStats(&currentMem)
	runtime.KeepAlive(scanner)
	runtime.KeepAlive(writer)

	var heapDelta uint64

	if currentMem.HeapAlloc >= baselineHeapAlloc {
		heapDelta = currentMem.HeapAlloc - baselineHeapAlloc
	}

	serializedBytes, err := serializedStateSize(filter)
	if err != nil {
		return nil, err
	}

	stats := map[string]any{
		"algorithm":           name,
		"algorithm_seed":      seed,
		"queries":             queries,
		"new_events":          newEvents,
		"duplicates_detected": duplicates,

		"go_heap_delta_bytes":      heapDelta,
		"memory_accounting_method": "HeapAlloc after GC minus pre-filter baseline",

		"serialized_state_bytes":             serializedBytes,
		"serialized_state_accounting_method": "WriteTo serialized representation",

		"conditional_insertion": true,
	}

	switch f := filter.(type) {
	case *boom.ScalableBloomFilter:
		stats["initial_filter_fpp"] = scalableInitialFPP
		stats["theoretical_fpp_upper_bound"] = scalableInitialFPP / (1.0 - scalableTightening)
		stats["capacity"] = f.Capacity()
		stats["capacity_unit"] = "bits"
		stats["hash_functions"] = f.K()
		stats["fill_ratio"] = f.FillRatio()
		stats["target_fpp"] = targetFPP
		stats["initial_hint"] = scalableInitialHint
		stats["tightening_ratio"] = scalableTightening

	case *boom.StableBloomFilter:
		stats["capacity"] = f.Cells()
		stats["capacity_unit"] = "cells"
		stats["hash_functions"] = f.K()
		stats["cells_to_decrement"] = f.P()
		stats["stable_point"] = f.StablePoint()
		stats["configured_fpp"] = f.FalsePositiveRate()

	case *boom.InverseBloomFilter:
		stats["capacity"] = f.Capacity()
		stats["capacity_unit"] = "slots"

	case *boom.CountingBloomFilter:
		stats["capacity"] = f.Capacity()
		stats["capacity_unit"] = "buckets"
		stats["hash_functions"] = f.K()
		stats["internal_insert_count"] = f.Count()
		stats["target_fpp"] = targetFPP

	case *boom.BloomFilter:
		stats["capacity"] = f.Capacity()
		stats["capacity_unit"] = "bits"
		stats["hash_functions"] = f.K()
		stats["internal_insert_count"] = f.Count()
		stats["target_fpp"] = targetFPP
	}

	return stats, nil
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: boom_bridge <algorithm> <seed>")
		os.Exit(1)
	}

	algorithm := strings.ToLower(os.Args[1])

	seed, err := strconv.ParseInt(os.Args[2], 10, 64)
	if err != nil {
		fmt.Fprintln(os.Stderr, "invalid algorithm seed:", err)
		os.Exit(1)
	}

	// Stable uses package-level math/rand for cell eviction.
	// Go must be started with GODEBUG=randseednop=0 for rand.Seed()
	// to control the global random generator in recent Go versions.
	if algorithm == "stable" &&
		!strings.Contains(os.Getenv("GODEBUG"), "randseednop=0") {
		fmt.Fprintln(
			os.Stderr,
			"Stable requires GODEBUG=randseednop=0",
		)
		os.Exit(1)
	}

	rand.Seed(seed)

	// Initialize I/O buffers before capturing the baseline.
	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 4096), 1024*1024)

	writer := bufio.NewWriter(os.Stdout)
	defer writer.Flush()

	// Capture baseline heap before constructing the filter.
	runtime.GC()

	var baselineMem runtime.MemStats
	runtime.ReadMemStats(&baselineMem)
	runtime.KeepAlive(scanner)
	runtime.KeepAlive(writer)

	baselineHeapAlloc := baselineMem.HeapAlloc

	filter, err := createFilter(algorithm)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}

	var queries uint64
	var newEvents uint64
	var duplicates uint64

	for scanner.Scan() {
		line := scanner.Text()

		// Special command used by the Python adapter to retrieve statistics.
		// Event identities in our dataset are comma-separated numeric fields,
		// so they cannot collide with this command.
		if line == "__STATS__" {
			stats, err := collectStats(
				algorithm,
				seed,
				filter,
				queries,
				newEvents,
				duplicates,
				baselineHeapAlloc,
				scanner,
				writer,
			)
			if err != nil {
				fmt.Fprintln(os.Stderr, "could not collect stats:", err)
				os.Exit(1)
			}

			if err := json.NewEncoder(writer).Encode(stats); err != nil {
				fmt.Fprintln(os.Stderr, "could not write stats:", err)
				os.Exit(1)
			}

			writer.Flush()
			return
		}

		if line == "" {
			fmt.Fprintln(os.Stderr, "empty event identity received")
			os.Exit(1)
		}

		queries++

		// A new byte slice is created for each event.
		// This is important for InverseBloomFilter, which retains references
		// to the byte slices inserted into its internal array.
		data := []byte(line)

		isDuplicate := testAndAddIfNew(filter, data)

		if isDuplicate {
			duplicates++
			fmt.Fprintln(writer, "1")
		} else {
			newEvents++
			fmt.Fprintln(writer, "0")
		}

		// Python waits for one response per event.
		if err := writer.Flush(); err != nil {
			fmt.Fprintln(os.Stderr, "could not flush response:", err)
			os.Exit(1)
		}
	}

	if err := scanner.Err(); err != nil {
		fmt.Fprintln(os.Stderr, "input error:", err)
		os.Exit(1)
	}
}
