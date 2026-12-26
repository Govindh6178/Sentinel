"""Outbound only. Credentials live in process memory."""
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog
import urllib.request
import urllib.parse
from engine import investigate, review

class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def send(url,key,action,payload,delivery=None):
    parsed=urllib.parse.urlsplit(url)
    if url!="http://127.0.0.1:8765" and (parsed.scheme!="https" or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username):
        raise ValueError("Use an HTTPS origin or the default local server.")
    req=urllib.request.Request(url+"/api/"+action,json.dumps(payload).encode(),
        {"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    if delivery and action=="report":
        req.add_header("Idempotency-Key",delivery)
    with urllib.request.build_opener(Direct).open(req,timeout=12) as response:
        return json.load(response)

def build(root,log,mode):
    d,src=investigate(root,log)
    analysis={}
    if mode!="Git only":
        analysis=review(d,src,mode=="Ollama")
    return dict(evidence=d,analysis=analysis)

def main():
    win=tk.Tk()
    win.title("Sentinel   /   Local agent")
    win.geometry("800x790")
    win.configure(bg="#f5f7fb")
    win.columnconfigure(0,weight=1)
    win.rowconfigure(1,weight=1)
    frame=ttk.Frame(win,padding=20)
    frame.grid(sticky="nsew",row=1,column=0)
    frame.columnconfigure(0,weight=1)
    frame.rowconfigure(7,weight=1)
    frame.rowconfigure(11,weight=2)
    tk.Label(win,text="  ◈   Sentinel    /    Local agent",font=("Segoe UI",16,"bold"),bg="#142035",fg="white",anchor="w",pady=14).grid(row=0,column=0,sticky="ew")
    def label(s,i):
        ttk.Label(frame,text=s,font=("Segoe UI",10,"bold")).grid(row=i,column=0,columnspan=2,sticky="w",pady=(6,3))
    def field(i,hide=False):
        e=ttk.Entry(frame,show="*" if hide else "",font=("Segoe UI",11))
        e.grid(row=i,column=0,sticky="ew",padx=(0,10))
        return e
    label("Workspace URL",0)
    url=field(1)
    url.insert(0,"http://127.0.0.1:8765")
    label("Agent key   /   kept in memory until you close this window",2)
    key=field(3,True)
    label("01    Local Git repository",4)
    root=field(5)
    def browse():
        path=filedialog.askdirectory()
        if path:
            root.delete(0,"end")
            root.insert(0,path)
    ttk.Button(frame,text="Browse…",command=browse).grid(row=5,column=1)
    label("02    Python traceback   /   stays on this device",6)
    def box(i):
        t=tk.Text(frame,height=5,font=("Consolas",10),wrap="word",padx=10,pady=8,relief="flat")
        t.grid(row=i,column=0,columnspan=2,sticky="nsew")
        return t
    log=box(7)
    mode=ttk.Combobox(frame,values=["Git only","Ollama","Gemini"],state="readonly")
    mode.current(0)
    mode.grid(row=8,column=0,sticky="w",pady=8)
    ttk.Label(frame,text="Gemini sends source and Git excerpts to Google during analysis. Use only with permission.").grid(row=9,column=0,columnspan=2,sticky="w")
    label("03    Review the exact report before sending",10)
    preview=box(11)
    preview.config(state="disabled")
    status=tk.StringVar(value="Paste a key from Agents in your dashboard.")
    ttk.Label(frame,textvariable=status,wraplength=510).grid(row=12,column=0,sticky="w",pady=10)
    connection=tk.StringVar(value="Disconnected")
    ttk.Label(frame,textvariable=connection).grid(row=1,column=1)
    results=queue.Queue()
    report=None
    delivery=None
    credentials=None
    def start(task,fn,*args):
        def worker():
            try:
                results.put((task,fn(*args),None))
            except Exception as exc:
                msg=str(exc)[:150] if isinstance(exc,ValueError) else type(exc).__name__+" • Check the key, folder, server or model settings."
                results.put((task,None,msg))
        threading.Thread(target=worker,daemon=True).start()
    def ping():
        start("ping",send,*credentials,"heartbeat",{})
    def connect():
        nonlocal credentials
        if not key.get().strip():
            return
        credentials=(url.get().strip().rstrip("/"),key.get().strip())
        for obj in (url,key,pair):
            obj.config(state="disabled")
        connection.set("Connecting…")
        ping()
    def display(data):
        preview.config(state="normal")
        preview.delete("1.0","end")
        if data:
            preview.insert("1.0",json.dumps(data,indent=2,ensure_ascii=False))
        preview.config(state="disabled")
    def analyze():
        nonlocal report
        report=None
        display(None)
        publish.config(state="disabled")
        inspect.config(state="disabled")
        status.set("Analyzing the selected snapshot…")
        start("build",build,root.get(),log.get("1.0","end"),mode.get())
    def submit():
        publish.config(state="disabled")
        inspect.config(state="disabled")
        status.set("Sending preview…")
        start("send",send,*credentials,"report",report,delivery)
    def drain():
        nonlocal report,credentials,delivery
        while not results.empty():
            task,value,error=results.get()
            if task=="ping":
                if error:
                    connection.set("Disconnected")
                    status.set(error)
                    credentials=None
                    publish.config(state="disabled")
                    for obj in (url,key,pair):
                        obj.config(state="normal")
                else:
                    connection.set("● Connected")
                    if report and inspect.instate(["!disabled"]):
                        publish.config(state="normal")
                    win.after(25000,ping)
                continue
            inspect.config(state="normal")
            if error:
                status.set(error)
            elif task=="build":
                import secrets
                delivery=secrets.token_hex(16)
                report=value
                display(value)
                status.set("Check source excerpts and commit metadata for secrets before sending.")
            else:
                report=None
                status.set("Sent incident #"+str(value["id"])+". Refresh the dashboard.")
            if report and credentials and connection.get()=="● Connected":
                publish.config(state="normal")
        win.after(150,drain)
    pair=ttk.Button(frame,text="Connect",command=connect)
    pair.grid(row=3,column=1)
    inspect=ttk.Button(frame,text="Analyze locally",command=analyze)
    inspect.grid(row=8,column=1)
    publish=ttk.Button(frame,text="Send preview",command=submit,state="disabled")
    publish.grid(row=12,column=1)
    drain()
    win.mainloop()

if __name__=="__main__":
    main()
