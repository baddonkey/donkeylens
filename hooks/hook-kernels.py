"""Bundle the dependency table that kernels reads while it is imported."""

from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("kernels", includes=["_internals/python_depends.json"])
