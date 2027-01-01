// vpmic: the default microphone through Apple voice processing (echo cancellation + the picked mic mode),
// as s16le mono on stdout. Idles with the microphone released. stdin: "go <n> <rate>" starts, "pause" releases
// the microphone, end of input exits. stderr: "live <n>" once audio flows after go n.
// "vpmic <rate>" starts at once. Never asks for permission: without it, it exits and Hermes uses the stock path.
import AVFoundation

func note(_ s: String) { FileHandle.standardError.write((s + "\n").data(using: .utf8)!) }
func fail(_ s: String, _ code: Int32) -> Never { note(s); exit(code) }
func modeName(_ m: AVCaptureDevice.MicrophoneMode) -> String {
    switch m { case .standard: return "standard"; case .wideSpectrum: return "wide spectrum"
               case .voiceIsolation: return "voice isolation"; @unknown default: return "mode \(m.rawValue)" }
}
signal(SIGPIPE, SIG_DFL)
let status = AVCaptureDevice.authorizationStatus(for: .audio)
if CommandLine.arguments.contains("--status") {
    print("permission \(status.rawValue) (3 = allowed), picked \(modeName(AVCaptureDevice.preferredMicrophoneMode))")
    exit(0)
}
guard status == .authorized else { fail("microphone permission not granted to this app", 3) }

final class Mic {
    let engine = AVAudioEngine()
    let lock = NSLock()
    private var out: AVAudioFormat?, converter: AVAudioConverter?, take = "", told = true, on = false
    private let mono: AVAudioFormat, format: AVAudioFormat

    init() {
        let input = engine.inputNode
        do { try input.setVoiceProcessingEnabled(true) } catch { fail("voice processing refused: \(error.localizedDescription)", 4) }
        if #available(macOS 14.0, *) {   // keep the spoken replies and other sound at normal volume
            input.voiceProcessingOtherAudioDuckingConfiguration = .init(enableAdvancedDucking: false, duckingLevel: .min)
        }
        format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0,
              let m = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: format.sampleRate, channels: 1, interleaved: false)
        else { fail("unusable input format", 5) }
        mono = m
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [unowned self] buffer, _ in self.write(buffer) }
        engine.prepare()
    }

    func go(_ name: String, _ rate: Double) {
        lock.lock()
        out = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: rate, channels: 1, interleaved: true)
        converter = out.flatMap { AVAudioConverter(from: mono, to: $0) }
        take = name; told = false; on = true
        lock.unlock()
        guard converter != nil else { fail("unusable rate", 5) }
        if !engine.isRunning {
            do { try engine.start() } catch { fail("engine did not start: \(error.localizedDescription)", 5) }
        }
    }

    func pause() {
        lock.lock(); on = false; lock.unlock()
        engine.pause()                                     // stops the hardware, keeps what start() needs
    }

    private func write(_ buffer: AVAudioPCMBuffer) {
        lock.lock(); defer { lock.unlock() }
        guard on, let out, let converter, let data = buffer.floatChannelData,
              let one = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: buffer.frameLength),
              let done = AVAudioPCMBuffer(pcmFormat: out, frameCapacity: AVAudioFrameCount(Double(buffer.frameLength) * out.sampleRate / format.sampleRate) + 64)
        else { return }
        one.frameLength = buffer.frameLength
        let step = format.isInterleaved ? Int(format.channelCount) : 1     // channel 0 is the processed voice
        for i in 0..<Int(buffer.frameLength) { one.floatChannelData![0][i] = data[0][i * step] }
        var given = false
        converter.convert(to: done, error: nil) { _, state in
            if given { state.pointee = .noDataNow; return nil }
            given = true; state.pointee = .haveData; return one
        }
        guard done.frameLength > 0 else { return }
        if !told {
            told = true
            note("picked \(modeName(AVCaptureDevice.preferredMicrophoneMode)), active \(modeName(AVCaptureDevice.activeMicrophoneMode))")
            note("live \(take)")
        }
        fwrite(done.int16ChannelData![0], 2, Int(done.frameLength), stdout); fflush(stdout)
    }
}

var mic = Mic(), stale = false, wanted = false             // main queue only
NotificationCenter.default.addObserver(forName: .AVAudioEngineConfigurationChange, object: nil, queue: nil) { _ in
    DispatchQueue.main.async {
        if !wanted { stale = true }                        // idle: a fresh engine at the next go
        else if !mic.engine.isRunning { fail("audio device changed", 6) }
    }
}
func command(_ line: String) {
    let word = line.split(separator: " ").map(String.init)
    if word.first == "go", word.count == 3, let rate = Double(word[2]) {
        if stale { mic = Mic(); stale = false }
        wanted = true
        mic.go(word[1], rate)
    } else if word.first == "pause" { wanted = false; mic.pause() }
}
if CommandLine.arguments.count > 1, Double(CommandLine.arguments[1]) != nil { command("go 0 \(CommandLine.arguments[1])") }
DispatchQueue.global().async {
    while let line = readLine() { DispatchQueue.main.async { command(line) } }
    exit(0)
}
dispatchMain()
