"""bubble_sort_optimized.py

冒泡排序示例程序：
- 使用冒泡排序对随机整数列表进行排序
- 保持原列表不被修改
"""

from __future__ import annotations
import random
from typing import List, TypeVar, MutableSequence

T = TypeVar("T")


def bubble_sort(arr: MutableSequence[T]) -> MutableSequence[T]:
    """使用冒泡排序返回已排序的新序列，不修改原序列。

    :param arr: 任意可变序列（元素可比较）
    :return: 排序后的新序列
    """
    # 拷贝数组，不修改原数组
    arr_copy = list(arr)
    n = len(arr_copy)

    # 外层只需到 n-1；若提前有序会 break
    for i in range(n - 1):
        swapped = False
        # 每一轮比较到 n-i-1 位置，右侧已经有序的部分无需再比较
        for j in range(0, n - i - 1):
            if arr_copy[j] > arr_copy[j + 1]:
                arr_copy[j], arr_copy[j + 1] = arr_copy[j + 1], arr_copy[j]
                swapped = True
        # 没有交换说明已经有序，提前退出
        if not swapped:
            break
    return arr_copy


def main() -> None:
    # 随机生成 10 个 1~100 的整数
    random_list: List[int] = [random.randint(1, 100) for _ in range(10)]
    print("排序前：", random_list)

    sorted_list = bubble_sort(random_list)
    print("排序后：", sorted_list)


if __name__ == "__main__":
    main()
