"""Local pause-length editing. Preserve speech, breaths and short consonant stops."""
import numpy as np
def pauses(wave,sr,amount):
    if amount==1:return wave
    width=max(1,int(sr*.01))
    frames=wave[:len(wave)//width*width].reshape(-1,width)
    quiet=np.max(abs(frames),axis=1)<.012
    spans=np.diff(np.r_[0,quiet.astype(int),0])
    result=[]
    prev=0
    for a,b in zip(np.flatnonzero(spans==1),np.flatnonzero(spans==-1)):
        if a==0 or b==len(quiet) or b-a<26:continue
        middle=(a+b)//2*width
        delta=round(max(.20*sr,(b-a)*width*amount)-(b-a)*width)
        if not delta:continue
        fade=int(.009*sr)
        ramp=np.linspace(0,1,fade,dtype=np.float32)
        if delta<0:
            i=middle+delta//2
            j=i-delta
            result.extend([wave[prev:i],wave[i:i+fade]*(1-ramp)+wave[j:j+fade]*ramp])
            prev=j+fade
        else:
            result.extend([wave[prev:middle-fade],wave[middle-fade:middle]*(1-ramp),np.zeros(delta,dtype=wave.dtype),wave[middle:middle+fade]*ramp])
            prev=middle+fade
    result.append(wave[prev:])
    return np.concatenate(result)
