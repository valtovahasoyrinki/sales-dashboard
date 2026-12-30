// Myyntiseuranta: Mac-sovellus, joka käynnistää Streamlit-palvelimen
// taustalle ja näyttää sen omassa ikkunassa. Käännetään skriptillä rakenna.sh.
import Cocoa
import WebKit

final class Sovellus: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private var ikkuna: NSWindow!
    private var selain: WKWebView!
    private var palvelin: Process?
    private var portti: UInt16 = 0
    private var valmis = false
    private var lopetetaan = false
    private let kaynnistysraja: TimeInterval = 90
    private let lokipolku = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Logs/Myyntiseuranta.log")

    // MARK: Elinkaari

    func applicationDidFinishLaunching(_ ilmoitus: Notification) {
        luoValikko()
        luoIkkuna()
        do {
            try kaynnistaPalvelin()
            odotaPalvelinta(alkaen: Date())
        } catch {
            naytaVirhe("Sovellusta ei voitu käynnistää.", error.localizedDescription)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ ilmoitus: Notification) {
        lopetetaan = true
        guard let p = palvelin, p.isRunning else { return }
        p.terminate()
        let raja = Date().addingTimeInterval(3)
        while p.isRunning && Date() < raja { usleep(50_000) }
        if p.isRunning { kill(p.processIdentifier, SIGKILL) }
    }

    // MARK: Palvelin

    private func kaynnistaPalvelin() throws {
        let info = Bundle.main.infoDictionary ?? [:]
        let resurssit = Bundle.main.resourceURL!
        // Paikallisessa kehitysversiossa polut tulevat Info.plististä,
        // jaettavassa versiossa kaikki on sovelluksen sisällä.
        let python = (info["AppPython"] as? String).map { URL(fileURLWithPath: $0) }
            ?? resurssit.appendingPathComponent("python/bin/python3")
        let koodi = (info["AppKoodi"] as? String).map { URL(fileURLWithPath: $0) }
            ?? resurssit.appendingPathComponent("sovellus")

        var ymparisto = ProcessInfo.processInfo.environment.filter { !$0.key.hasPrefix("PYTHON") }
        ymparisto["PYTHONNOUSERSITE"] = "1"
        ymparisto["PYTHONDONTWRITEBYTECODE"] = "1"
        ymparisto["PYTHONUTF8"] = "1"
        if info["AppKoodi"] == nil {
            // Myynnit pidetään sovelluksen ulkopuolella, jotta ne säilyvät päivityksissä
            let data = try FileManager.default
                .url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
                .appendingPathComponent("Myyntiseuranta", isDirectory: true)
            try FileManager.default.createDirectory(at: data, withIntermediateDirectories: true)
            ymparisto["MYYNTI_DATA_KANSIO"] = data.path
        }

        portti = try vapaaPortti()
        try? FileManager.default.createDirectory(
            at: lokipolku.deletingLastPathComponent(), withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: lokipolku.path, contents: nil)
        let loki = try FileHandle(forWritingTo: lokipolku)

        let p = Process()
        p.executableURL = python
        p.arguments = [resurssit.appendingPathComponent("kaynnista.py").path, String(portti)]
        p.currentDirectoryURL = koodi
        p.environment = ymparisto
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = loki
        p.standardError = loki
        p.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                guard let self = self, !self.lopetetaan else { return }
                self.naytaVirhe("Myyntiseuranta sammui yllättäen.",
                                "Avaa sovellus uudelleen. Tallennetut myynnit ovat tallessa.")
            }
        }
        try p.run()
        palvelin = p
    }

    private func vapaaPortti() throws -> UInt16 {
        let s = socket(AF_INET, SOCK_STREAM, 0)
        guard s >= 0 else { throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno)) }
        defer { close(s) }
        var osoite = sockaddr_in()
        osoite.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        osoite.sin_family = sa_family_t(AF_INET)
        osoite.sin_addr.s_addr = inet_addr("127.0.0.1")
        var koko = socklen_t(MemoryLayout<sockaddr_in>.size)
        let onnistui = withUnsafeMutablePointer(to: &osoite) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                Darwin.bind(s, $0, koko) == 0 && getsockname(s, $0, &koko) == 0
            }
        }
        guard onnistui else { throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno)) }
        return UInt16(bigEndian: osoite.sin_port)
    }

    private var osoite: URL { URL(string: "http://127.0.0.1:\(portti)/")! }

    private func odotaPalvelinta(alkaen alku: Date) {
        guard !lopetetaan else { return }
        if Date().timeIntervalSince(alku) > kaynnistysraja {
            naytaVirhe("Myyntiseuranta ei käynnistynyt.", "Kokeile avata sovellus uudelleen.")
            return
        }
        var pyynto = URLRequest(url: osoite.appendingPathComponent("_stcore/health"))
        pyynto.timeoutInterval = 2
        pyynto.cachePolicy = .reloadIgnoringLocalCacheData
        URLSession.shared.dataTask(with: pyynto) { [weak self] _, vastaus, _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                if (vastaus as? HTTPURLResponse)?.statusCode == 200 {
                    self.valmis = true
                    self.selain.load(URLRequest(url: self.osoite))
                } else {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
                        self.odotaPalvelinta(alkaen: alku)
                    }
                }
            }
        }.resume()
    }

    private func naytaVirhe(_ otsikko: String, _ teksti: String) {
        guard !lopetetaan else { return }
        lopetetaan = true
        let h = NSAlert()
        h.alertStyle = .critical
        h.messageText = otsikko
        h.informativeText = teksti + "\n\nJos ongelma toistuu, lähetä lokitiedosto tekijälle."
        h.addButton(withTitle: "Sulje")
        h.addButton(withTitle: "Näytä lokitiedosto")
        if h.runModal() == .alertSecondButtonReturn {
            NSWorkspace.shared.activateFileViewerSelecting([lokipolku])
        }
        NSApp.terminate(nil)
    }

    // MARK: Ikkuna ja valikot

    private func luoIkkuna() {
        selain = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        selain.navigationDelegate = self
        selain.uiDelegate = self
        ikkuna = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        ikkuna.title = "Myyntiseuranta"
        ikkuna.appearance = NSAppearance(named: .aqua) // sovelluksessa on vain vaalea teema
        ikkuna.minSize = NSSize(width: 420, height: 500)
        ikkuna.contentView = selain
        ikkuna.isReleasedWhenClosed = false
        ikkuna.center()
        ikkuna.setFrameAutosaveName("Paaikkuna")
        selain.loadHTMLString("""
            <html lang="fi"><body style="margin:0;height:100vh;display:flex;align-items:center;\
            justify-content:center;background:#F3F4F6;color:#5B616E;font:16px -apple-system">
            <p>Avataan myyntiseurantaa…</p></body></html>
            """, baseURL: nil)
        ikkuna.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func luoValikko() {
        let paa = NSMenu()
        func valikko(_ nimi: String, _ kohdat: [NSMenuItem]) {
            let v = NSMenu(title: nimi)
            kohdat.forEach(v.addItem)
            let k = NSMenuItem()
            k.submenu = v
            paa.addItem(k)
        }
        func kohta(_ nimi: String, _ toiminto: Selector?, _ nappain: String) -> NSMenuItem {
            NSMenuItem(title: nimi, action: toiminto, keyEquivalent: nappain)
        }
        valikko("Myyntiseuranta", [
            kohta("Tietoja sovelluksesta", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""),
            .separator(),
            kohta("Kätke Myyntiseuranta", #selector(NSApplication.hide(_:)), "h"),
            .separator(),
            kohta("Lopeta Myyntiseuranta", #selector(NSApplication.terminate(_:)), "q"),
        ])
        valikko("Muokkaa", [
            kohta("Kumoa", Selector(("undo:")), "z"),
            kohta("Tee sittenkin", Selector(("redo:")), "Z"),
            .separator(),
            kohta("Leikkaa", #selector(NSText.cut(_:)), "x"),
            kohta("Kopioi", #selector(NSText.copy(_:)), "c"),
            kohta("Sijoita", #selector(NSText.paste(_:)), "v"),
            kohta("Valitse kaikki", #selector(NSText.selectAll(_:)), "a"),
        ])
        valikko("Näytä", [
            kohta("Lataa uudelleen", #selector(lataaUudelleen), "r"),
            kohta("Suurenna", #selector(suurenna), "+"),
            kohta("Pienennä", #selector(pienenna), "-"),
            kohta("Todellinen koko", #selector(todellinenKoko), "0"),
        ])
        valikko("Ikkuna", [
            kohta("Pienennä Dockiin", #selector(NSWindow.performMiniaturize(_:)), "m"),
            kohta("Sulje", #selector(NSWindow.performClose(_:)), "w"),
        ])
        NSApp.mainMenu = paa
    }

    @objc private func lataaUudelleen() { if valmis { selain.load(URLRequest(url: osoite)) } }
    @objc private func suurenna() { selain.pageZoom = min(selain.pageZoom + 0.1, 2) }
    @objc private func pienenna() { selain.pageZoom = max(selain.pageZoom - 0.1, 0.6) }
    @objc private func todellinenKoko() { selain.pageZoom = 1 }

    // MARK: Linkit ja lataukset

    private func onOma(_ url: URL) -> Bool {
        ["about", "blob", "data"].contains(url.scheme ?? "")
            || (url.host == "127.0.0.1" && url.port == Int(portti))
    }

    func webView(_ w: WKWebView, decidePolicyFor n: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = n.request.url else { return decisionHandler(.cancel) }
        if n.shouldPerformDownload && onOma(url) { return decisionHandler(.download) }
        if onOma(url) || n.targetFrame?.isMainFrame == false { return decisionHandler(.allow) }
        avaaSelaimessa(url)
        decisionHandler(.cancel)
    }

    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let liite = (r.response as? HTTPURLResponse)?
            .value(forHTTPHeaderField: "Content-Disposition")?.hasPrefix("attachment") ?? false
        decisionHandler(liite || !r.canShowMIMEType ? .download : .allow)
    }

    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration,
                 for n: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = n.request.url {
            if onOma(url) { w.load(n.request) } else { avaaSelaimessa(url) }
        }
        return nil
    }

    private func avaaSelaimessa(_ url: URL) {
        if ["http", "https", "mailto"].contains(url.scheme ?? "") { NSWorkspace.shared.open(url) }
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { lataaUudelleen() }

    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) {
        d.delegate = self
    }

    func webView(_ w: WKWebView, navigationResponse: WKNavigationResponse, didBecome d: WKDownload) {
        d.delegate = self
    }

    // Ilman tätä WKWebView ei avaa tiedostonvalintaa lainkaan
    func webView(_ w: WKWebView, runOpenPanelWith parametrit: WKOpenPanelParameters,
                 initiatedByFrame kehys: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel()
        p.canChooseFiles = true
        p.canChooseDirectories = parametrit.allowsDirectories
        p.allowsMultipleSelection = parametrit.allowsMultipleSelection
        p.beginSheetModal(for: ikkuna) { vastaus in
            completionHandler(vastaus == .OK ? p.urls : nil)
        }
    }

    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename nimi: String,
                  completionHandler: @escaping (URL?) -> Void) {
        let p = NSSavePanel()
        p.nameFieldStringValue = nimi
        p.directoryURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
        p.beginSheetModal(for: ikkuna) { vastaus in
            guard vastaus == .OK, let url = p.url else { return completionHandler(nil) }
            // Käyttäjä on vahvistanut korvaamisen, mutta WKDownload ei kirjoita vanhan
            // päälle: siirretään vanha tiedosto roskakoriin
            if FileManager.default.fileExists(atPath: url.path) {
                try? FileManager.default.trashItem(at: url, resultingItemURL: nil)
            }
            completionHandler(url)
        }
    }

    func download(_ d: WKDownload, didFailWithError virhe: Error, resumeData: Data?) {
        if (virhe as NSError).code == NSURLErrorCancelled { return }
        let h = NSAlert()
        h.messageText = "Tiedoston tallennus epäonnistui."
        h.informativeText = virhe.localizedDescription
        h.beginSheetModal(for: ikkuna)
    }
}

@main
enum Paaohjelma {
    static func main() {
        let app = NSApplication.shared
        let sovellus = Sovellus()
        app.delegate = sovellus
        app.setActivationPolicy(.regular)
        withExtendedLifetime(sovellus) { app.run() }
    }
}
