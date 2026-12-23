"""Algorithme sans relation avec le tri à bulles : Fibonacci."""


def fibonacci(n):
    if n < 2:
        return n
    previous = 0
    current = 1
    for i in range(2, n + 1):
        following = previous + current
        previous = current
        current = following
    return current
