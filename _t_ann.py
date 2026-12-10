import sys
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
from services.announcement_service import AnnouncementService
class L:
    def warning(self,*a,**k): pass
    def info(self,*a,**k): pass
    def debug(self,*a,**k): pass
class A:
    config = {"announcement": {"enabled": True, "source_url": "", "fallback_urls": []}}
    logger = L()
d = AnnouncementService(A()).fetch()
print("title:", d["title"])
print("source:", d["source"])
print("has our repo:", "Jessicaisleep" in d["content"])
print("has upstream repo:", "MieMieeeee" in d["content"])
print("---content---")
print(d["content"])
