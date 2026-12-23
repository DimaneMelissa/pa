#include <stdio.h>

int *bubble_sort(int values[], int n) {
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n - i - 1; j++) {
            if (values[j] > values[j + 1]) {
                int temp = values[j];
                values[j] = values[j + 1];
                values[j + 1] = temp;
            }
        }
    }
    return values;
}

int main(void) {
    int data[] = {5, 2, 9, 1};
    bubble_sort(data, 4);
    printf("%d\n", data[0]);
    return 0;
}
