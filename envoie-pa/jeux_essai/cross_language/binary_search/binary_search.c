#include <stdio.h>

int binary_search(int values[], int n, int target) {
    int low = 0;
    int high = n - 1;
    while (low <= high) {
        int middle = (low + high) / 2;
        if (values[middle] == target) {
            return middle;
        } else if (values[middle] < target) {
            low = middle + 1;
        } else {
            high = middle - 1;
        }
    }
    return -1;
}

int main(void) {
    int data[] = {1, 3, 5, 7};
    printf("%d\n", binary_search(data, 4, 5));
    return 0;
}
