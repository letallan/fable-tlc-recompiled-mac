// Export function ownership and conservative dispatch metadata from the analyzed PE32 listing.
//@category Fable
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.util.*;
import java.io.*;
import java.nio.file.*;

public class ExportFableMap extends GhidraScript {
    private static String hex(long offset) {
        String value = Long.toHexString(offset);
        return "00000000".substring(value.length()) + value;
    }

    private static void span(PrintWriter out, long owner, long start, long end, StringBuilder lengths) {
        if (lengths.length() > 0) {
            out.println((start == owner ? "" : hex(owner)) + "\t" + hex(start) + "\t" +
                (end - start) + "\t" + lengths);
            lengths.setLength(0);
        }
    }

    public void run() throws Exception {
        Path dir = Path.of(getScriptArgs()[0]);
        Files.createDirectories(dir);
        Listing listing = currentProgram.getListing();
        ReferenceManager refs = currentProgram.getReferenceManager();
        FunctionManager functions = currentProgram.getFunctionManager();
        long functionCount = 0, instructionCount = 0, byteCount = 0;
        Set<Address> tableTargets = new HashSet<>();
        try (PrintWriter spans = new PrintWriter(Files.newBufferedWriter(dir.resolve("spans.tsv")));
             PrintWriter tables = new PrintWriter(Files.newBufferedWriter(dir.resolve("tables.tsv")));
             PrintWriter entries = new PrintWriter(Files.newBufferedWriter(dir.resolve("entries.tsv")));
             PrintWriter noreturn = new PrintWriter(Files.newBufferedWriter(dir.resolve("noreturn.tsv")))) {
            spans.println("function\tstart\tbytes\tlengths");
            tables.println("function\tsite\ttargets");
            entries.println("address\towner\tkind");
            noreturn.println("address\tkind");
            for (Function f : functions.getFunctions(true)) {
                monitor.checkCancelled();
                Address ownerAddress = f.getEntryPoint();
                if (listing.getInstructionAt(ownerAddress) == null) continue;
                long owner = ownerAddress.getOffset(), start = 0, end = 0;
                StringBuilder lengths = new StringBuilder();
                for (Instruction inst : listing.getInstructions(f.getBody(), true)) {
                    long pc = inst.getAddress().getOffset();
                    if (pc != end) {
                        span(spans, owner, start, end, lengths);
                        start = pc;
                    }
                    int len = inst.getLength();
                    lengths.append(Character.forDigit(len, 16));
                    end = pc + len;
                    instructionCount++;
                    byteCount += len;
                    if (inst.getFlowType().isJump() && inst.getFlowType().isComputed()) {
                        List<String> destinations = new ArrayList<>();
                        for (Address target : inst.getFlows()) {
                            if (listing.getInstructionAt(target) != null &&
                                functions.getFunctionContaining(target) != null) {
                                destinations.add(hex(target.getOffset()));
                                tableTargets.add(target);
                            }
                        }
                        if (!destinations.isEmpty()) tables.println(hex(owner) + "\t" +
                            hex(pc) + "\t" + String.join(",", destinations));
                    }
                }
                span(spans, owner, start, end, lengths);
                if (f.hasNoReturn()) noreturn.println(hex(owner) + "\tfunction");
                functionCount++;
            }
            AddressIterator referenced = refs.getReferenceDestinationIterator(currentProgram.getMemory(), true);
            for (Address target : referenced) {
                monitor.checkCancelled();
                if (listing.getInstructionAt(target) == null) continue;
                Function owner = functions.getFunctionContaining(target);
                if (owner == null || owner.getEntryPoint().equals(target)) continue;
                String kind = tableTargets.contains(target) ? "table" : null;
                if (kind == null) {
                    for (Reference r : refs.getReferencesTo(target)) {
                        if (r.getReferenceType().isFlow() && !owner.getBody().contains(r.getFromAddress())) {
                            kind = "branch";
                            break;
                        }
                        if (r.getReferenceType().isData()) kind = "data";
                    }
                }
                if (kind != null) entries.println(hex(target.getOffset()) + "\t" +
                    hex(owner.getEntryPoint().getOffset()) + "\t" + kind);
            }
        }
        Files.writeString(dir.resolve("metadata.txt"),
            "format=recomp-code-map-v3\nstatus=complete\nprogram=" + currentProgram.getName() +
            "\nexecutable_sha256=" + currentProgram.getExecutableSHA256().toLowerCase(Locale.ROOT) +
            "\nlanguage=" + currentProgram.getLanguageID() + "\nimage_base=" +
            hex(currentProgram.getImageBase().getOffset()) + "\nfunctions=" + functionCount +
            "\ninstructions=" + instructionCount + "\ninstruction_bytes=" + byteCount +
            "\nprovenance=ghidra-12.1.3\n");
    }
}
