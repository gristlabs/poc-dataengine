from typing import Any


class Mem:
  def __init__(self, size: int = 1):
    self.cache = dict()
    self.size = size
  
  def __getitem__(self, name: Any) -> Any:
    if self.size > 1 and not name in self.cache:
      mem = Mem(self.size - 1)
      self.cache[name] = mem
      return mem
    return self.cache.get(name, None)

  def __contains__(self, name: Any) -> bool:
    return name in self.cache

  def __setitem__(self, name: Any, value: Any):
    assert self.size == 1
    self.cache[name] = value

  def remove(self, name: Any):
    if name in self.cache:
      del self.cache[name]


m = Mem(3)

m["aa"]["bb"]["cc"] = 1

print(m["aa"]["bb"]["cc"])
print(m["aa"]["bb"])
print(m["aa"])

print("aa" in m)
print("bb" in m["aa"])
print("cc" in m["aa"]["bb"])

m["aa"]["bb"].remove("cc")
print("cc" in m["aa"]["bb"])


print(1 in m["aa"]["bb"])
print(1 in m["aa"])