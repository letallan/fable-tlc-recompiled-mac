#import <AppKit/AppKit.h>
#include <SDL3/SDL_init.h>
#include "imports.h"
#include "loader.h"
#include "win32.h"

namespace {
struct Agreement {
    std::string path;
    bool accepted = false;
};

void SDLCALL show_agreement(void *context) {
    auto &agreement = *static_cast<Agreement *>(context);
    @autoreleasepool {
        NSString *path = [[NSFileManager defaultManager]
            stringWithFileSystemRepresentation:agreement.path.c_str()
                                        length:agreement.path.size()];
        NSData *bytes = [NSData dataWithContentsOfFile:path];
        NSAttributedString *terms =
            bytes ? [[NSAttributedString alloc] initWithRTF:bytes documentAttributes:nil] : nil;
        NSAlert *alert = [[NSAlert alloc] init];
        alert.messageText = @"Fable: The Lost Chapters";
        if (!terms.length) {
            alert.informativeText = @"Could not open eula.rtf in the selected Steam installation.";
            [alert addButtonWithTitle:@"Close"];
            [alert runModal];
            return;
        }
        NSScrollView *scroll = [[NSScrollView alloc] initWithFrame:NSMakeRect(0, 0, 600, 350)];
        scroll.hasVerticalScroller = YES;
        scroll.borderType = NSBezelBorder;
        NSTextView *text =
            [[NSTextView alloc] initWithFrame:NSMakeRect(0, 0, scroll.contentSize.width, 350)];
        text.editable = NO;
        text.verticallyResizable = YES;
        text.autoresizingMask = NSViewWidthSizable;
        text.textContainer.widthTracksTextView = YES;
        [text.textStorage setAttributedString:terms];
        scroll.documentView = text;
        alert.informativeText = @"Please review the license agreement supplied with your game.";
        alert.accessoryView = scroll;
        NSButton *agree = [alert addButtonWithTitle:@"I Agree"];
        NSButton *decline = [alert addButtonWithTitle:@"Decline"];
        agree.keyEquivalent = @"";
        decline.keyEquivalent = @"\033";
        [text scrollRangeToVisible:NSMakeRange(0, 0)];
        agreement.accepted = [alert runModal] == NSAlertFirstButtonReturn;
    }
}
// The pinned Fable EXE prepares the title, explanation, and mandatory-exit flag
// before invoking its localized hardware warning procedure at 0x0099d8c0.
struct HardwareWarning {
    std::string title, explanation;
    bool exit_only, suppress = false;
    int choice = 2;
};

NSString *from_ansi(const std::string &text) {
    return [[NSString alloc] initWithBytes:text.data()
                                    length:text.size()
                                  encoding:NSWindowsCP1252StringEncoding];
}

void SDLCALL show_hardware_warning(void *context) {
    auto &warning = *static_cast<HardwareWarning *>(context);
    @autoreleasepool {
        NSAlert *alert = [[NSAlert alloc] init];
        alert.messageText = from_ansi(warning.title) ?: @"Fable: The Lost Chapters";
        alert.informativeText = from_ansi(warning.explanation) ?: @"Hardware configuration warning";
        if (!warning.exit_only) {
            [alert addButtonWithTitle:@"Continue Anyway"];
            [alert addButtonWithTitle:@"Continue in Safe Mode"];
            alert.showsSuppressionButton = YES;
        }
        [alert addButtonWithTitle:@"Exit"];
        NSModalResponse result = [alert runModal];
        if (!warning.exit_only) {
            if (result == NSAlertFirstButtonReturn)
                warning.choice = 0;
            if (result == NSAlertSecondButtonReturn)
                warning.choice = 1;
            warning.suppress = alert.suppressionButton.state == NSControlStateValueOn;
        }
    }
}

} // namespace

static bool fable_dialog(X86 *cpu) {
    const auto *strings = loader_module_named("strings.dll");
    if (strings && arg(cpu, 0) == strings->base && arg(cpu, 3) == 0x0099d8c0 &&
        loader_module_containing(arg(cpu, 1)) == strings) {
        HardwareWarning warning{gm_str(0x013bce40, 128), gm_str(0x013bca38, 1024),
                                rd32(0x013bce3c) != 0};
        SDL_RunOnMainThread(show_hardware_warning, &warning, true);
        if (warning.choice != 2)
            wr32(0x013bd6f4, warning.suppress);
        set_eax(cpu, warning.choice);
        return true;
    }
    const auto *module = loader_module_named("Eula.dll");
    if (!module || arg(cpu, 0) != module->base)
        return false;
    const uint32_t resource = arg(cpu, 1), procedure = arg(cpu, 3) - module->base;
    if (!((resource == 200 && procedure == 0x1d80) || (resource == 103 && procedure == 0x2130)))
        return false;
    Agreement agreement{win32_host_path("eula.rtf")};
    const bool shown = SDL_RunOnMainThread(show_agreement, &agreement, true);
    // EBUEula persists this dialog result and treats any nonzero value as agreement.
    set_eax(cpu, shown && agreement.accepted ? 1 : 0);
    return true;
}

extern bool (*recomp_game_dialog)(X86 *);
__attribute__((constructor)) static void register_fable_dialog() {
    recomp_game_dialog = fable_dialog;
}
