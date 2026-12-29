"""Axes and calendar buckets shared by the timeline and grouped plots."""
from math import ceil,floor,log10

SINGLE_ROLL=0
TIMELINE_GRAINS={1:"按月",3:"按季度",12:"按年",SINGLE_ROLL:"按单卷"}


def axis_range(values,metric,zero=False):
    values=[v for v in values if v is not None]
    cap={"average":5,"rate":100}.get(metric)
    if not values:values=[0,cap or 1]
    low,high=min(values),max(values)
    if zero:low=0
    minimum=.2 if metric=="average" else 1
    if high-low<minimum:low=max(0,low-minimum/2);high=max(low+minimum,high)
    raw=(high-low)/4;mag=10**floor(log10(raw))
    step=next(i*mag for i in (1,2,2.5,5,10) if i*mag>=raw)
    if metric not in ("average","rate"):step=max(1,ceil(step))
    low=max(0,round(floor(low/step)*step,6));high=round(ceil(high/step)*step,6)
    if cap:high=min(cap,high)
    if low>=high:low=max(0,high-step)
    ticks=[round(low+i*step,6) for i in range(1+int((high-low)/step+1e-8))]
    if ticks[-1]<high:ticks.append(high)
    return low,high,ticks


def month_num(value):
    y,m=map(int,value.split("-"));return y*12+m-1


def month_text(n):return f"{n//12:04d}-{n%12+1:02d}"


def period_step(months,width,label_width=87):
    if not months:return 1
    slots=max(2,int(width)//label_width)
    for step in (1,3,6,12,24,60,120,240,600,1200):
        if len({n//step for n in months})<=slots:return step
    return max(months)-min(months)+1


def period_name(start,end,step):
    if start==end:return month_text(start)
    if step==3 and start%3==0 and end==start+2:return f"{start//12} Q{start%12//3+1}"
    if step==6 and start%6==0 and end==start+5:return f"{start//12} "+("上半年" if start%12==0 else "下半年")
    if step>=12 and start%12==0 and end%12==11:return str(start//12) if start//12==end//12 else f"{start//12}–{end//12}"
    return month_text(start)+"–"+(f"{end%12+1:02d}" if start//12==end//12 else month_text(end))
