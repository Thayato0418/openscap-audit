import AppKit
import WebKit
import UniformTypeIdentifiers

import Security

// The dedicated viewer certificate is pinned to this build. No global trust change.
final class APITransport: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    let der: Data
    let endpoint: String
    init(_ folder:URL) {
        der = (try? Data(contentsOf: folder.appendingPathComponent("viewer.der"))) ?? Data()
        #if QA
        endpoint = "https://127.0.0.1:"+CommandLine.arguments[1]+"/v1/"
        #else
        endpoint = "https://192.0.2.134:9443/v1/"
        #endif
    }
    lazy var session:URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.urlCache=nil
        c.httpCookieStorage=nil
        c.urlCredentialStorage=nil
        c.httpShouldSetCookies=false
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        c.timeoutIntervalForRequest = 20
        c.timeoutIntervalForResource = 45
        return URLSession(configuration:c,delegate:self,delegateQueue:nil)
    }()
    func urlSession(_ session:URLSession, didReceive challenge:URLAuthenticationChallenge,completionHandler:@escaping (URLSession.AuthChallengeDisposition,URLCredential?)->Void){
        guard challenge.protectionSpace.authenticationMethod==NSURLAuthenticationMethodServerTrust,
              let trust=challenge.protectionSpace.serverTrust,
              let anchor=SecCertificateCreateWithData(nil,der as CFData),
              let chain=SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf=chain.first, SecCertificateCopyData(leaf) as Data == der,
              SecTrustSetAnchorCertificates(trust,[anchor] as CFArray)==errSecSuccess,
              SecTrustSetAnchorCertificatesOnly(trust,true)==errSecSuccess,
              SecTrustEvaluateWithError(trust,nil) else {
            completionHandler(.cancelAuthenticationChallenge,nil);return
        }
        completionHandler(.useCredential,URLCredential(trust:trust))
    }
    func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,newRequest request:URLRequest,completionHandler:@escaping (URLRequest?)->Void){
        completionHandler(nil)
    }
    func request(_ path:String, token:String?=nil, credentials:[String:String]?=nil, completion:@escaping @MainActor (Int,Data)->Void) {
        var request=URLRequest(url:URL(string:endpoint+path)!)
        request.httpMethod=["results","session"].contains(path) ? "GET" : "POST"
        if let key=token {request.setValue("Bearer "+key,forHTTPHeaderField:"Authorization")}
        if let fields=credentials {
            request.setValue("application/json",forHTTPHeaderField:"Content-Type")
            request.httpBody=try? JSONSerialization.data(withJSONObject:fields)
        }
        session.dataTask(with:request){data,response,error in
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            let value=data ?? Data()
            DispatchQueue.main.async{completion(status,value)}
        }.resume()
    }
}

@MainActor
final class Viewer: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var pending = false
    var loaded = false
    var watcher: Timer?
    var contents: URL {
        #if QA
        return URL(fileURLWithPath:CommandLine.arguments[2])
        #else
        return Bundle.main.resourceURL!
        #endif
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = WKWebsiteDataStore.nonPersistent()
        config.userContentController.add(self, name: "action")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.allowsBackForwardNavigationGestures = false
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        let area=NSSize(width:min(1400,screen.width-48),height:min(915,screen.height-52))
        window = NSWindow(contentRect: NSRect(origin:.zero,size:area),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title = "OpenSCAP Viewer"
        window.isRestorable = false
        window.isReleasedWhenClosed = false
        window.titlebarAppearsTransparent = true
        window.backgroundColor = .white
        window.minSize = NSSize(width:930,height:610)
        window.contentView = web
        window.center()
        #if QA
        window.setContentSize(NSSize(width:1280,height:820))
        #else
        window.setFrameAutosaveName("ScapViewerMainWindow")
        #endif
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        do {
            let html=try String(contentsOf: contents.appendingPathComponent("viewer.html"),encoding:.utf8)
            web.loadHTMLString(html,baseURL:nil)
        } catch { NSAlert(error:error).runModal() }
        watcher = Timer.scheduledTimer(withTimeInterval:1, repeats:true) { [weak self] _ in
            Task { @MainActor in self?.checkSession() }
        }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool { true }
    func webView(_ webView:WKWebView, didFinish navigation: WKNavigation!) {
        loaded = true

        #if QA
        if let file=try? String(contentsOf:contents.appendingPathComponent("test.js"),encoding:.utf8){
            web.evaluateJavaScript(file)
        }
        DispatchQueue.main.asyncAfter(deadline:.now()+2.5) { self.testPage() }
        #endif
    }
    func webView(_ webView:WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler:@escaping (WKNavigationActionPolicy)->Void) {
        decisionHandler(navigationAction.request.url?.absoluteString=="about:blank" ? .allow : .cancel)
    }
    var token:String?
    var deadline=Date.distantPast
    var checking=false
    var lastCheck=Date.distantPast
    var epoch=0
    var dialog:NSSavePanel?
    lazy var api=APITransport(contents)
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        guard let key=token else{return .terminateNow}
        token=nil
        var replied=false
        let done = { if !replied {replied=true; sender.reply(toApplicationShouldTerminate:true)} }
        api.request("logout",token:key){_,_ in done()}
        DispatchQueue.main.asyncAfter(deadline:.now()+2){done()}
        return .terminateLater
    }
    func webViewWebContentProcessDidTerminate(_ webView:WKWebView){
        logout()
        if let html=try? String(contentsOf: contents.appendingPathComponent("viewer.html"),encoding:.utf8){
            web.loadHTMLString(html,baseURL:nil)
        }
    }
    func call(_ fn:String,_ obj:Any){
        guard loaded,let bytes=try? JSONSerialization.data(withJSONObject:obj) else{return}
        web.evaluateJavaScript("window."+fn+"('"+bytes.base64EncodedString()+"')") { _,error in
            if error != nil {NSLog("Viewer UI not ready")}
        }
    }
    func login(user:String,password:String) {
        guard loaded,token==nil,!pending else{return}
        pending=true
        let stamp=epoch
        api.request("login",credentials:["user":user,"password":password]){[weak self] status,data in
            guard let self=self,self.epoch==stamp else{return}
            self.pending=false
            guard status==200,let entry=try? JSONSerialization.jsonObject(with:data) as? [String:Any],let key=entry["token"] as? String,let ttl=entry["expires_in"] as? Int,ttl>0 else {
                self.call("authError",["status":status]);return
            }
            self.token=key
            self.deadline=Date().addingTimeInterval(Double(min(ttl,900)))
            self.lastCheck=Date()
            self.refresh()
        }
    }
    func checkSession(){
        guard let key=token else{return}
        if Date()>=deadline {logout("セッションの有効期限が切れました。再ログインしてください。");return}
        if !pending && !checking && Date().timeIntervalSince(lastCheck)>=30 {
            checking=true
            api.request("session",token:key){[weak self] status,_ in
                guard let self=self,self.token==key else{return}
                self.checking=false
                self.lastCheck=Date()
                if status != 200 {self.logout("セッションを確認できません。再ログインしてください。")}
            }
        }
    }
    @objc func doLogout(){logout()}
    func logout(_ message:String=""){
        let key=token
        epoch+=1
        token=nil
        pending=false
        checking=false
        deadline=Date.distantPast
        dialog?.cancel(nil)
        dialog=nil
        call("lockViewer",["message":message])
        if let k=key{api.request("logout",token:k){_,_ in }}
    }
    @objc func refresh(){
        guard !pending,let key=token else{return}
        guard Date()<deadline else{logout();return}
        pending=true
        call("setBusy",["busy":true])
        api.request("results",token:key){[weak self] status,body in
            guard let self=self,self.token==key else{return}
            self.pending=false
            guard status==200,Date()<self.deadline,
                let json=try? JSONSerialization.jsonObject(with:body) as? [String:Any],
                let uid=json["user"] as? String,let role=json["role"] as? String,
                ["admin","super_admin"].contains(role),let audit=json["audit"] as? [String:Any],
                let inventory=audit["inventory"] as? [String:String],!inventory.isEmpty,
                let rows=audit["scans"] as? [[String:Any]],rows.allSatisfy({inventory[$0["node"] as? String ?? ""] != nil}) else{
                self.logout(status==401 ? "再ログインしてください。" : "取得に失敗しました。DBとネットワークを確認してください。");return
            }
            self.lastCheck=Date()
            self.call("loadSession",["user":uid,"role":role,"audit":audit,"expires":self.deadline.timeIntervalSince1970])
        }
    }
    @objc func focusSearch(){if token != nil{web.evaluateJavaScript("document.getElementById('search')?.focus()")}}
    @objc func saveCSV(){if token != nil{web.evaluateJavaScript("window.saveCSV()")}}
    func userContentController(_ userContentController: WKUserContentController,didReceive message: WKScriptMessage){
        guard message.frameInfo.isMainFrame else{return}
        if let str=message.body as? String{
            if str=="logout"{logout()}
            if str=="refresh"{refresh()}
            return
        }
        guard let entry=message.body as? [String:String] else{return}
        if let user=entry["user"],let password=entry["password"]{login(user:user,password:password);return}
        guard let key=token,let csv=entry["csv"],csv.utf8.count<=16_000_000,Date()<deadline,dialog==nil else{return}
        api.request("export",token:key){[weak self] status,_ in
            guard let self=self,self.token==key,self.dialog==nil else{return}
            guard status==200,Date()<self.deadline else{self.logout("権限の再確認が必要です。");return}
            #if QA
            print("CSV rows",csv.components(separatedBy:"\r\n").count-2)
            #else
            let panel=NSSavePanel()
            self.dialog=panel
            panel.allowedContentTypes=[.commaSeparatedText]
            panel.nameFieldStringValue="OpenSCAP-"+ISO8601DateFormatter().string(from:Date()).prefix(10)+".csv"
            panel.beginSheetModal(for:self.window){ result in
                self.dialog=nil
                guard result == .OK,let target=panel.url,self.token==key,Date()<self.deadline else{return}
                do{try Data(("\u{FEFF}"+csv).utf8).write(to:target,options:.atomic)
                    try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:target.path)
                }catch{NSAlert(error:error).runModal()}
            }
            #endif
        }
    }
    func buildMenu(){
        let menu=NSMenu()
        for (label,items) in [
            ("OpenSCAP Viewer",[("OpenSCAP Viewer を終了","terminate:","q")]),
            ("ファイル",[("DBから更新","refresh","r"),("CSVを書き出す","saveCSV","s"),("ログアウト","doLogout","l"),("閉じる","performClose:","w")]),
            ("編集",[("取り消す","undo:","z"),("カット","cut:","x"),("コピー","copy:","c"),("ペースト","paste:","v"),("すべてを選択","selectAll:","a"),("検索","focusSearch","f")]),
            ("ウインドウ",[("しまう","performMiniaturize:","m"),("拡大／縮小","performZoom:","")])
        ] {
            let submenu=NSMenu(title:label)
            let top=NSMenuItem()
            top.submenu=submenu
            menu.addItem(top)
            for (title,action,key) in items {
                let item=submenu.addItem(withTitle:title,action:NSSelectorFromString(action),keyEquivalent:key)
                if !action.contains(":"){item.target=self}
            }
        }
        NSApp.mainMenu=menu
    }
    #if QA
    func testPage() {
        let js=CommandLine.arguments.count>4 ? CommandLine.arguments[4] : "document.title"
        web.evaluateJavaScript(js){v,e in
            print("test",v ?? "-",e?.localizedDescription ?? "")
            DispatchQueue.main.asyncAfter(deadline:.now()+0.45){
                self.web.takeSnapshot(with:nil){ img,err in
                    if let data=img?.tiffRepresentation, let bitmap=NSBitmapImageRep(data:data), let out=bitmap.representation(using:.png,properties:[:]) {
                        try? out.write(to:URL(fileURLWithPath:CommandLine.arguments[3]))
                    }
                    NSApp.terminate(nil)
                }
            }
        }
    }
    #endif
}
MainActor.assumeIsolated {
let app=NSApplication.shared
let delegate=Viewer()
app.setActivationPolicy(.regular)
app.delegate=delegate
withExtendedLifetime(delegate) { app.run() }
}
