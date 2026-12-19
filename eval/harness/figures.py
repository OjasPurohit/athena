"""Render a standalone evaluation figure from recorded measurements."""
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np


def render(out, folder):
    plt.rcParams.update({"font.size":10, "axes.spines.top":False, "axes.spines.right":False,
                         "axes.spines.left":False, "axes.spines.bottom":False,
                         "xtick.color":"#42576a", "ytick.color":"#18374a",
                         "text.color":"#18374a", "axes.labelcolor":"#42576a",
                         "axes.axisbelow":True, "svg.fonttype":"none"})
    teal, slate, amber = "#00796e", "#426382", "#bc5018"
    fig = plt.figure(figsize=(12,6.7))
    fig.text(.055,.92,"Athena   /   Synthetic triage evaluation",fontsize=20,weight="bold")
    fig.text(.055,.86,"Five held-out days    •    Generator-defined novelty    •    No live or human-labelled data",fontsize=11)
    left = fig.add_axes([.129,.19,.315,.54])
    right = fig.add_axes([.602,.19,.33,.54])
    left.set_title("Final session ranking",loc="left",pad=18,weight="bold")
    names = ("B0","B1","D1","D2","D3","D3b","D4","D6","priority")
    labels = ("B0   Rules","B1   Baseline","D1   Full IF","D2   Oblique","D3   Half-space",
              "D3b   Distance","D4   LOF","D6   Ensemble","Priority")
    for y,k in enumerate(names):
        row = out["ranking"][k]
        x = row["average_precision_mean"]
        low, high = row["average_precision_ci95"]
        color = teal if k in ("D1","D6","priority") else slate
        left.plot([low,high],[y,y],color=color,lw=2)
        left.scatter(x,y,s=52,color=color,zorder=4)
        left.text(1.04,y,f"{x:.3f}",va="center",ha="left",fontsize=9)
    left.set(yticks=range(len(names)),yticklabels=labels,xlim=(0,1),ylim=(8.6,-.6),
             xlabel="Mean average precision")
    left.tick_params(length=0,pad=7)
    left.grid(axis="x",color="#dce5e7")
    right.set_title("Daily admissions by policy",loc="left",pad=18,weight="bold")
    days=out["flag_latency"]["full"]
    x=np.arange(len(days))
    true=[d["true_admissions"] for d in days]
    false=[d["false_admissions"] for d in days]
    raw=[d["admitted"] for d in out["flag_latency"]["no_budget_control"]]
    right.bar(x,true,.55,color=teal,label="New family")
    right.bar(x,false,.55,bottom=true,color=slate,label="Recurring family")
    right.plot(x,raw,marker="o",color=amber,label="Total without cap")
    right.axhline(20,lw=1,ls="--",color="#182e43")
    right.set(ylim=(0,max(70,max(raw)+14)),xticks=x,xticklabels=[d["day"][5:] for d in days],
              xlabel="Simulated UTC date  (month-day)",ylabel="Sessions")
    right.grid(axis="y",color="#dce5e7")
    right.legend(loc="upper center",frameon=False,ncol=3,fontsize=8,columnspacing=1,handlelength=1.2)
    for i, val in enumerate(true):
        right.text(i,22,f"{val} new",ha="center",fontsize=9)
    fig.text(.055,.05,"Intervals resample whole test days. The daily cap is 20. Final rankings use full sessions, while admissions use only events seen so far.",fontsize=9)
    fig.savefig(folder/"triage.png",dpi=160)
    plt.close(fig)
