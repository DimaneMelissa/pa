# Calcule un terme de la suite de Fibonacci (version renommée et reformatée)

def compute_fibonacci(limit):
    if limit < 2:
        return limit

    a = 0
    b = 1

    for step in range(2, limit + 1):
        next_value = a + b
        a = b
        b = next_value

    return b
