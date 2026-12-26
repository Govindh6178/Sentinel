"""Bounded read-only investigation and patch review. No model-directed execution."""
import time

ROLES = {
    "investigator": ("Choose history to inspect the previous edit or context to inspect surrounding lines. "
                     "Prefer history when available. State one tentative cause.", {"tool":["history","context"],"hypothesis":None}),
    "repair": ("Use the supplied evidence to diagnose the exception and suggest a regression test. "
               "When the previous implementation clearly addressed this error, restore that statement. "
               "Otherwise propose the smallest supported correction to the failing line. "
               "Use original and replacement strings without line numbers. If requirements are unclear, "
               "set both strings to empty. Never change tests or import dependencies.",
               {"diagnosis":None,"test":None,"original":None,"replacement":None}),
    "reviewer": ("Independently assess whether the diff corrects the exception and preserves the apparent contract. "
                 "Reject unrelated changes, dangerous code and unsupported assumptions. Use revise for a concrete "
                 "correctable defect, abstain for insufficient evidence, accept only for a supported fix. "
                 "Give one short reason.", {"decision":["accept","revise","abstain"],"reason":None})
}


def schema(role):
    return {"type":"object","properties":{k:dict(type="string",**({"enum":v} if v else {}))
        for k,v in ROLES[role][1].items()},"required":list(ROLES[role][1])}


def run(data,src,local,ask,patch):
    started=time.monotonic()
    events=[]
    usage=[]
    line=src[data["line"]-1].rstrip("\r\n")
    frame={k:data[k] for k in ("path","line","error","function")}
    frame.update(statement=line[:1000],history_available=bool(data["changes"]))

    def call(role,inputs):
        if time.monotonic()-started>220:
            raise TimeoutError("Agent budget exhausted")
        model,reply,count=ask({"role":role,"evidence":inputs},local)
        if not isinstance(reply,dict):
            raise ValueError("Invalid model output")
        for field,choices in ROLES[role][1].items():
            value=reply.get(field)
            if not isinstance(value,str) or len(value)>4000 or (choices and value not in choices):
                raise ValueError("Invalid "+role+" field: "+field)
        usage.append(count)
        events.append(role)
        return model,reply

    model,plan=call("investigator",frame)
    tool=plan["tool"] if data["changes"] else "context"
    events.append("read "+tool)
    evidence=dict(frame,hypothesis=plan["hypothesis"])
    evidence[tool]=data["changes"][:1] if tool=="history" else data["context"][:3500]
    verdict="abstain"
    reason="No supported patch proposed."
    exported=""
    for attempt in (1,2):
        _,candidate=call("repair",evidence)
        if not candidate["diagnosis"].strip() or not candidate["test"].strip():
            raise ValueError("Missing diagnosis or regression check")
        if candidate["original"]==line.strip() and candidate["replacement"].strip():
            candidate["replacement"]=candidate["replacement"].strip()
        try:
            diff=patch(data,src,candidate)
        except (SyntaxError,ValueError) as exc:
            events.append("validation rejected")
            reason="Edit rejected by local validation: "+type(exc).__name__
            evidence.update(feedback=reason,previous=candidate,context=data["context"][:3500])
            continue
        if not diff:
            reason="No supported edit returned."
            break
        events.append("syntax passed")
        _,critic=call("reviewer",dict(frame,context=data["context"][:3500],
                      history=data["changes"][:1],diff=diff[:5000],test=candidate["test"]))
        reason=critic["reason"]
        events.append(critic["decision"])
        if critic["decision"]=="accept" and reason.strip() and len(diff)<=5000:
            exported=diff
            verdict="proposed"
            break
        if len(diff)>5000:
            reason="Edit exceeded the review window."
            break
        if critic["decision"]!="revise" or not reason.strip():
            break
        evidence.update(previous=candidate,feedback=reason,context=data["context"][:3500],history=data["changes"][:1])
    return dict(model=model,diagnosis=candidate["diagnosis"],test=candidate["test"],diff=exported,
        attempts=attempt,verdict=verdict,reason=reason,steps=events,calls=len(usage),
        usage=usage,seconds=round(time.monotonic()-started,2))
