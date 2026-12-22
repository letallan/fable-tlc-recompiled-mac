// Seed confirmed FableDecomp function entries in otherwise undefined or unowned code.
//@category Fable
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import java.nio.file.*;

public class SeedFableFunctions extends GhidraScript {
    public void run() throws Exception {
        int added = 0, owned = 0, missing = 0;
        for (String line : Files.readAllLines(Path.of(getScriptArgs()[0]))) {
            monitor.checkCancelled();
            Address entry = toAddr(line);
            if (getFunctionContaining(entry) != null) {
                owned++;
            } else if (getInstructionAt(entry) == null && !disassemble(entry)) {
                missing++;
            } else if (createFunction(entry, null) != null) {
                added++;
            }
        }
        println("Added=" + added + " existing functions or interior=" + owned + " undecodable=" + missing);
    }
}
