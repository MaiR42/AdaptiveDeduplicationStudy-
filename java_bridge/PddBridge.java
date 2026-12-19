
import com.github.jparkie.pdd.ProbabilisticDeDuplicator;
import com.github.jparkie.pdd.impl.BSBFDeDuplicator;
import com.github.jparkie.pdd.impl.BSBFSDDeDuplicator;
import com.github.jparkie.pdd.impl.RLBSBFDeDuplicator;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/**
 * Persistent Java bridge for the PDD deduplication algorithms.
 *
 * Arguments:
 *   algorithm numBits numHashFunctions randomSeed
 *
 * Input:
 *   One event key per line.
 *
 * Output:
 *   0 = classified as distinct
 *   1 = classified as duplicate
 */
public class PddBridge {

    private static ProbabilisticDeDuplicator createAlgorithm(
            String algorithm,
            long numBits,
            int numHashFunctions,
            long randomSeed
    ) {
        switch (algorithm.toLowerCase()) {
            case "bsbf":
                return new BSBFDeDuplicator(
                        numBits, numHashFunctions, randomSeed
                );

            case "bsbfsd":
                return new BSBFSDDeDuplicator(
                        numBits, numHashFunctions, randomSeed
                );

            case "rlbsbf":
                return new RLBSBFDeDuplicator(
                        numBits, numHashFunctions, randomSeed
                );

            default:
                throw new IllegalArgumentException(
                        "Unknown algorithm: " + algorithm
                );
        }
    }

    public static void main(String[] args) throws Exception {

        if (args.length != 4) {
            System.err.println(
                    "Usage: PddBridge <algorithm> <numBits> "
                    + "<numHashFunctions> <randomSeed>"
            );
            System.exit(1);
        }

        String algorithm = args[0];
        long numBits = Long.parseLong(args[1]);
        int numHashFunctions = Integer.parseInt(args[2]);
        long randomSeed = Long.parseLong(args[3]);

        ProbabilisticDeDuplicator deduplicator = createAlgorithm(
                algorithm,
                numBits,
                numHashFunctions,
                randomSeed
        );

        BufferedReader reader = new BufferedReader(
                new InputStreamReader(System.in, StandardCharsets.UTF_8)
        );

        String line;

        while ((line = reader.readLine()) != null) {

            byte[] eventKey = line.getBytes(StandardCharsets.UTF_8);

            // PDD returns true for distinct events.
            // Our benchmark expects true for detected duplicates.
            boolean isDistinct = deduplicator.classifyDistinct(eventKey);

            System.out.println(isDistinct ? "0" : "1");
            System.out.flush();
        }
    }
}
