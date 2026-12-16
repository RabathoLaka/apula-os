"""Prepare and verify a user-space Mesa lavapipe driver for Apula on Linux."""
import argparse
import ctypes as c
import json
import os
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("manifest", type=Path, help="Mesa lvp_icd.json")
parser.add_argument("driver", type=Path, help="libvulkan_lvp.so from the same Mesa build")
parser.add_argument("output", type=Path, help="path for the generated ICD manifest")
args = parser.parse_args()
src, driver, icd = (p.resolve() for p in (args.manifest, args.driver, args.output))
if icd in (src, driver):
    parser.error("Output must be distinct from the source manifest and driver")
if not src.is_file() or not driver.is_file():
    parser.error("Both source manifest and driver must exist")
manifest = json.loads(src.read_text(encoding="utf-8"))
if "libvulkan_lvp.so" not in Path(manifest["ICD"]["library_path"]).name:
    parser.error("This manifest is not a Mesa lavapipe manifest")
manifest["ICD"]["library_path"] = str(driver)
os.environ["VK_DRIVER_FILES"] = str(icd)
os.environ.setdefault("LP_NUM_THREADS", "4")
icd.write_text(json.dumps(manifest) + "\n", encoding="utf-8")

class App(c.Structure):
    _fields_=[("type",c.c_int),("next",c.c_void_p),("app",c.c_char_p),("appver",c.c_uint32),("engine",c.c_char_p),("engver",c.c_uint32),("api",c.c_uint32)]
class Create(c.Structure):
    _fields_=[("type",c.c_int),("next",c.c_void_p),("flags",c.c_uint32),("app",c.POINTER(App)),("num_layers",c.c_uint32),("layers",c.c_void_p),("num_ext",c.c_uint32),("ext",c.c_void_p)]
class Extension(c.Structure):
    _fields_=[("name",c.c_char*256),("version",c.c_uint32)]
vk=c.CDLL("libvulkan.so.1")
vk.vkCreateInstance.argtypes=[c.POINTER(Create),c.c_void_p,c.POINTER(c.c_void_p)]
vk.vkEnumeratePhysicalDevices.argtypes=[c.c_void_p,c.POINTER(c.c_uint32),c.POINTER(c.c_void_p)]
vk.vkGetPhysicalDeviceProperties.argtypes=[c.c_void_p,c.c_void_p]
vk.vkEnumerateDeviceExtensionProperties.argtypes=[c.c_void_p,c.c_char_p,c.POINTER(c.c_uint32),c.POINTER(Extension)]
vk.vkDestroyInstance.argtypes=[c.c_void_p,c.c_void_p]
def check(status):
    if status: raise RuntimeError(f"Vulkan result {status}")
app=App(0,None,b"Apula renderer",0,None,0,(1<<22)|(2<<12))
instance=c.c_void_p()
check(vk.vkCreateInstance(c.byref(Create(1,None,0,c.pointer(app),0,None,0,None)),None,c.byref(instance)))
n=c.c_uint32()
try:
    check(vk.vkEnumeratePhysicalDevices(instance,c.byref(n),None))
    devices=(c.c_void_p*n.value)()
    check(vk.vkEnumeratePhysicalDevices(instance,c.byref(n),devices))
    for dev in devices:
        properties=c.create_string_buffer(4096)
        vk.vkGetPhysicalDeviceProperties(dev,properties)
        name=properties.raw[20:276].split(b"\x00",1)[0].decode()
        count=c.c_uint32()
        check(vk.vkEnumerateDeviceExtensionProperties(dev,None,c.byref(count),None))
        exts=(Extension*count.value)()
        check(vk.vkEnumerateDeviceExtensionProperties(dev,None,c.byref(count),exts))
        available=any(x.name==b"VK_EXT_external_memory_host" for x in exts)
        print(json.dumps({"renderer":name,"guest_ram_pointer_import_extension":available,"renderer_probe_passed":available,"icd_manifest":str(icd)}))
        if available: break
    else: raise SystemExit(2)
finally:
    vk.vkDestroyInstance(instance,None)
