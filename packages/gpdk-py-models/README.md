# GPDK Python models

Install `gpdk-py-models` to use the GPDK SAX models without layout tools:

```python
import gpdk_py_models as models

scattering = models.straight(wl=1.55, length=100.0)
registry = models.get_models()
```

The wheel includes the wavelength/geometry lookup data used by the couplers.
Install `gpdk-py-models[active]` for the Circulax models in
`gpdk_py_models.active`, including photodetectors, thermal heaters and ring
modulators. Importing ordinary SAX models does not require Circulax.

Model functions, parameter defaults, ports and aliases preserve their existing
GPDK behaviour. This is a Python source distribution: installation and imports
perform no model compilation or downloads. Callers own model preparation and
artifact management. Supported source capture depends on the selected tools;
this package does not claim that every Python model can already be compiled or
captured as a graph. The SAX, Circulax and Verilog-A device families may describe
different physics despite similar names.
