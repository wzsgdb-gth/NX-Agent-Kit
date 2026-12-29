# Third-party notices

EngGate's original code is distributed under [Apache-2.0](../LICENSE). This directory keeps the notices for the components used to build the Windows x64 release.

| Component | License material |
| --- | --- |
| Boost.JSON and other Boost headers, version 1.82 | [Boost Software License 1.0](Boost.txt) |
| MinGW-w64 runtime | [Runtime notices](MinGW-w64.txt) |
| winpthreads | [Copyright and license notices](winpthreads.txt) |
| GCC 13.2 runtime libraries, including libstdc++ and libgcc | [GPLv3](GPLv3.txt) and [GCC Runtime Library Exception](GCC-runtime-exception.txt) |

The source tree uses externally installed headers and a compiler. The prebuilt executable statically links its C++ dependencies. Windows system libraries are provided by the operating system. Python is optional for demos and tests and is distributed separately.
