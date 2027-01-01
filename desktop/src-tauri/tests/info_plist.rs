//! macOS bundle usage descriptions, checked as data.
//!
//! agy is a child process of the app bundle when it records voice input, so macOS reads the
//! microphone permission purpose from this app's Info.plist. Without the keys the system cannot
//! ask the user for access and `/voice` fails silently.

use std::path::Path;

fn info_plist() -> String {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("Info.plist");
    std::fs::read_to_string(path).expect("Info.plist is readable")
}

#[test]
fn microphone_and_audio_usage_descriptions_are_declared() {
    let plist = info_plist();

    for key in [
        "NSMicrophoneUsageDescription",
        "NSAudioCaptureUsageDescription",
    ] {
        let entry = format!("<key>{key}</key>");
        assert!(plist.contains(&entry), "Info.plist is missing {key}");
    }
}
