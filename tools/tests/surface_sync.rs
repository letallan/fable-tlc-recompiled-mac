//! Run the actual engine gate against a queue whose submissions we can pause.
use std::sync::{Arc, Barrier};
use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};

mod wgpu {
    pub struct Queue;
    pub type CommandBuffer = Box<dyn FnOnce() + Send>;
    pub struct SubmissionIndex;
    pub struct Device;
    pub struct SurfaceConfiguration {
        pub width: u32,
        pub height: u32,
    }
    pub struct Surface<'a>(pub &'a (dyn Fn() + Sync));

    impl Queue {
        pub fn submit(&self, commands: impl IntoIterator<Item = CommandBuffer>) -> SubmissionIndex {
            for command in commands {
                command();
            }
            SubmissionIndex
        }
    }

    impl Surface<'_> {
        pub fn configure(&self, _: &Device, _: &SurfaceConfiguration) {
            (self.0)();
        }
    }
}

include!(env!("FABLE_SURFACE_TEST"));

#[test]
fn renderer_and_presenter_can_submit_concurrently() {
    let both = Arc::new(Barrier::new(2));
    std::thread::scope(|scope| {
        for _ in 0..2 {
            let both = Arc::clone(&both);
            scope.spawn(move || {
                let command: wgpu::CommandBuffer = Box::new(move || {
                    both.wait();
                });
                surface_sync::submit(&wgpu::Queue, [command]);
            });
        }
    });
}

#[test]
fn configuration_never_overlaps_submissions_or_another_resize() {
    let resize = Arc::new(AtomicUsize::new(0));
    let active = Arc::new(AtomicUsize::new(0));
    let total = Arc::new(AtomicUsize::new(0));
    let start = Barrier::new(6);
    std::thread::scope(|scope| {
        for _ in 0..4 {
            scope.spawn(|| {
                start.wait();
                for _ in 0..4096 {
                    let (resize, active, total) =
                        (Arc::clone(&resize), Arc::clone(&active), Arc::clone(&total));
                    let command: wgpu::CommandBuffer = Box::new(move || {
                        active.fetch_add(1, SeqCst);
                        std::thread::yield_now();
                        assert_eq!(resize.load(SeqCst), 0);
                        total.fetch_add(1, SeqCst);
                        active.fetch_sub(1, SeqCst);
                    });
                    surface_sync::submit(&wgpu::Queue, [command]);
                }
            });
        }
        for _ in 0..2 {
            scope.spawn(|| {
                let configure = || {
                    assert_eq!(resize.fetch_add(1, SeqCst), 0);
                    std::thread::yield_now();
                    assert_eq!(active.load(SeqCst), 0);
                    assert_eq!(resize.fetch_sub(1, SeqCst), 1);
                };
                start.wait();
                for _ in 0..1024 {
                    surface_sync::configure(
                        &wgpu::Surface(&configure), &wgpu::Device,
                        &wgpu::SurfaceConfiguration { width: 1920, height: 1200 },
                    );
                }
            });
        }
    });
    assert_eq!(total.load(SeqCst), 4 * 4096);
    assert_eq!(active.load(SeqCst), 0);
    assert_eq!(resize.load(SeqCst), 0);
}
