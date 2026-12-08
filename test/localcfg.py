# -*- coding: utf-8 -*-
# localcfg.py — параметры этой машины из test\local_paths.txt (в репозитории
# его нет: там реальные пути и имена клипов разработчика; пример файла —
# local_paths.example.txt). Тесты, которым нужны реальные клипы, берут их отсюда
# и останавливаются с подсказкой, если файла нет.
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_MISSING = object()


def need(key):
    """Значение ключа из local_paths.txt; без него — остановка с подсказкой."""
    val = _MISSING
    path = os.path.join(HERE, "local_paths.txt")
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8-sig"):
            ln = ln.strip()
            if ln.startswith(key + "="):
                val = ln[len(key) + 1:].strip()
    if not val:
        sys.exit("нет значения «%s» в %s — скопируйте local_paths.example.txt "
                 "в local_paths.txt и впишите свои пути" % (key, path))
    return val
