# Linux CPU rendering

Apula can prepare a local Mesa lavapipe ICD manifest without a hardware GPU. Supply a trusted Mesa installation or extracted distribution package. The tool needs Python 3, the system Vulkan loader, and the matching Mesa userspace dependencies; it does not install packages or change system settings.

```sh
python3 runtime/lavapipe.py /path/to/lvp_icd.json /path/to/libvulkan_lvp.so ./apula-lavapipe.json
```

Point `VK_DRIVER_FILES` at the generated manifest for the renderer process. The command enumerates a Vulkan device and requires it to advertise `VK_EXT_external_memory_host`. That is a capability check, not a guest boot or proof that a particular guest surface imports successfully. The upstream [vphone-linux WSL notes](https://github.com/YahiaAngelo/vphone-linux/blob/main/docs/WSL.md) show a graphical guest using lavapipe on that separate environment.

On the private Debian x86-64 cloud host, the probe loaded Mesa 25.0.7, enumerated llvmpipe (LLVM 19.1.7), and reported the extension. RAM, shared memory and host virtualization device access remain separate requirements. The App Store install and Gym Cosmos launch have not passed.
