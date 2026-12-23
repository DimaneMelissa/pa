#include <stdio.h>

long fibonacci(int n) {
    if (n < 2) {
        return n;
    }
    long previous = 0;
    long current = 1;
    for (int i = 2; i <= n; i++) {
        long following = previous + current;
        previous = current;
        current = following;
    }
    return current;
}

int main(void) {
    printf("%ld\n", fibonacci(10));
    return 0;
}
