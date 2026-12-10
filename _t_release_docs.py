import sys, os, tempfile, shutil
sys.path.insert(0, r"D:\ComfyUI\tela-launcher")
os.chdir(r"D:\ComfyUI\tela-launcher")
import build
print("RELEASE_DOC_FILES =", build.RELEASE_DOC_FILES)
dest = tempfile.mkdtemp()
n = build.step_copy_release_docs(dest, os.getcwd())
print("copied:", n)
for f in sorted(os.listdir(dest)):
    p = os.path.join(dest, f)
    print(f"  {f}  {os.path.getsize(p)} bytes")
# 关键：发布出去的「使用说明.md」内容必须是我们新写的 README
readme = open("README.md", encoding="utf-8").read()
shipped = open(os.path.join(dest, "使用说明.md"), encoding="utf-8").read()
print("shipped == README.md :", readme == shipped)
print("shipped 含 tela 章节:", "tela 视频引擎" in shipped)
print("shipped 含旧功能'大按钮区':", "大按钮区" in shipped)
shutil.rmtree(dest, ignore_errors=True)
