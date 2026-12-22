// Test target only. Post paired events to Fable's own Cocoa queue, without moving
// the system cursor or sending events to another process.
#import <AppKit/AppKit.h>
#include <cstdlib>
#include <initializer_list>
#include <cstring>

static void postMiddle(NSInteger windowNumber, NSPoint point, bool down, int hold) {
    NSWindow *window = [NSApp windowWithWindowNumber:windowNumber];
    if (!window || (down && (!window.isKeyWindow || !NSApp.active))) return;
    NSEvent *event = [NSEvent mouseEventWithType:down ? NSEventTypeOtherMouseDown : NSEventTypeOtherMouseUp
        location:point modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime
        windowNumber:windowNumber context:nil eventNumber:0 clickCount:1 pressure:down ? 1 : 0];
    if (event && event.buttonNumber != 2 && event.CGEvent) {
        CGEventRef cg = CGEventCreateCopy(event.CGEvent);
        CGEventSetIntegerValueField(cg, kCGMouseEventButtonNumber, 2);
        CGEventSetIntegerValueField(cg, kCGMouseEventWindowUnderMousePointer, windowNumber);
        CGEventSetIntegerValueField(cg, kCGMouseEventWindowUnderMousePointerThatCanHandleThisEvent, windowNumber);
        event = [NSEvent eventWithCGEvent:cg];
        CFRelease(cg);
    }
    if (event.buttonNumber != 2 || !event || event.windowNumber != windowNumber) {
        fprintf(stderr, "[middle-test] bad Cocoa event\n");
        return;
    }
    fprintf(stderr, "[middle-test] %s hold_ms=%d\n", down ? "down" : "up", hold);
    [NSApp postEvent:event atStart:NO];
}

__attribute__((constructor)) static void middleTest() {
    const char *request = std::getenv("FABLE_QA_MIDDLE");
    if (!request || strcmp(request, "1") != 0) return;
    int delay = 76000;
    for (int hold : {40, 100, 2000, 40, 100, 3200}) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, delay * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
            NSWindow *window = NSApp.keyWindow;
            if (!window || !NSApp.active || window.contentView.bounds.size.width < 600) return;
            NSInteger number = window.windowNumber;
            NSRect bounds = window.contentView.bounds;
            NSPoint point = NSMakePoint(NSMidX(bounds), NSMidY(bounds));
            postMiddle(number, point, true, hold);
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, hold * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
                postMiddle(number, point, false, hold);
            });
        });
        delay += hold + 2000;
    }
}
