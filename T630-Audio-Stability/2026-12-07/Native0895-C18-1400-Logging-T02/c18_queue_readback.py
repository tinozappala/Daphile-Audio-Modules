"""Use the exact per-entry native playlist API when status lacks its metadata loop."""


def exact_queue(net,player):
    s=lambda:net.rpc(player,["status",0,64,"tags:u"])
    a=s()
    n=int(a.get("playlist_tracks",0))
    if "sync_master" in a or "sync_slaves" in a or not 1<=n<=64:
        raise RuntimeError("single known player and bounded nonempty queue required")
    urls=[x.get("url") for x in a.get("playlist_loop",[])]
    if len(urls)!=n or any(not x for x in urls):
        urls=[net.rpc(player,["playlist","path",str(i),"?"]).get("_path") for i in range(n)]
        if any(not isinstance(x,str) or not x.startswith("file:") for x in urls):
            raise RuntimeError("native playlist paths incomplete")
        b=s()
        fields=("playlist_timestamp","playlist_tracks","playlist_cur_index","mode","playlist repeat","playlist shuffle","mixer volume")
        if not a.get("playlist_timestamp") or any(a.get(k)!=b.get(k) for k in fields):
            raise RuntimeError("queue shape or transport changed during per-entry readback")
    idx=int(a["playlist_cur_index"])
    if not 0<=idx<n:
        raise RuntimeError("invalid native playlist cursor")
    return {"urls":urls,"index":idx,"mode":a.get("mode"),"time":float(a.get("time",0)),"volume":a["mixer volume"],
            "repeat":a["playlist repeat"],"shuffle":a["playlist shuffle"]}
