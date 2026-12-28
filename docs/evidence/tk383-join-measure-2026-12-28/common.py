import sys, os, time, random, shutil, resource, tempfile
WT=os.path.abspath(os.path.join(os.path.dirname(__file__),'..','..','..'))
sys.path[:0]=[WT, WT+'/src']
import warnings; warnings.simplefilter('ignore')
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from benchmarks import full_scale as fs
D=os.environ.get('T383_DIR', os.path.join(tempfile.gettempdir(),'t383'))   # the databases
os.makedirs(D,exist_ok=True)
def world(scale, share=0.5):
    return gen.make_world('confluence', scale, seed=20261206, restricted_share=share, overlap=0.6)
def engine(path):
    return base.make_engine(path, wal=True)
def small_group(w):
    ix=w.index
    small=min(ix.groups,key=lambda g:(len(ix.group_users[g]),g))
    outside=[u for u in ix.users if u not in ix.group_users[small]]
    return small, outside, len(ix.group_users[small])
def cpu():
    r=resource.getrusage(resource.RUSAGE_SELF); return r.ru_utime+r.ru_stime
def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
