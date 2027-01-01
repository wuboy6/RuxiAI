"""Offline QR Model 2, version 4-L, byte encoding, one 80+20 block, mask 0."""


def matrix(text):
    raw=text.encode('ascii')
    if len(raw)>78:raise ValueError('邀请地址过长')
    bits='0100'+format(len(raw),'08b')+''.join(format(x,'08b') for x in raw)+'0000'
    data=[int(bits[i:i+8],2) for i in range(0,len(bits),8)]
    data+=([236,17]*40)[:80-len(data)]

    def mul(a,b):
        out=0
        while b:
            if b&1:out^=a
            b>>=1
            a=(a<<1)^(0x11d if a&128 else 0)
        return out

    generator=[1]
    root=1
    for _ in range(20):
        generator=[x^mul(y,root) for x,y in zip(generator+[0],[0]+generator)]
        root=mul(root,2)
    rem=data+[0]*20
    for n in range(80):
        factor=rem[n]
        for j,k in enumerate(generator):rem[n+j]^=mul(factor,k)
    stream=iter(''.join(format(x,'08b') for x in data+rem[-20:])+'0000000')
    a=[[None]*33 for _ in range(33)]
    for i in range(33):a[6][i]=a[i][6]=int(i%2==0)
    for xx,yy in [(3,3),(29,3),(3,29),(26,26)]:
        small=xx==26
        radius=2 if small else 4
        for y in range(max(yy-radius,0),min(33,yy+radius+1)):
            for x in range(max(xx-radius,0),min(33,xx+radius+1)):
                r=max(abs(x-xx),abs(y-yy))
                a[y][x]=int(r in ((0,2) if small else (0,1,3)))
    for i in range(15):
        bit=(0x77c4>>i)&1
        if i<8:a[8][32-i]=bit
        else:a[18+i][8]=bit
        if i<=7:a[i if i<6 else i+1][8]=bit
        else:a[8][7 if i==8 else 14-i]=bit
    a[25][8]=1
    up=True
    for col in range(32,0,-2):
        if col<=6:col-=1
        for y in (range(32,-1,-1) if up else range(33)):
            for x in (col,col-1):
                if a[y][x] is None:a[y][x]=int(next(stream))^int((x+y)%2==0)
        up=not up
    return a


def svg(text):
    cells=''.join(f'M{x+4} {y+4}h1v1h-1z' for y,row in enumerate(matrix(text)) for x,c in enumerate(row) if c)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 41 41" width="328" height="328" shape-rendering="crispEdges">'
            '<rect width="41" height="41" fill="white"/><path d="'+cells+'"/></svg>').encode('ascii')
