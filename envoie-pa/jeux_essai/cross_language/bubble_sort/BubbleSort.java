import java.util.Arrays;

public class BubbleSort {
    public static int[] bubbleSort(int[] values) {
        int n = values.length;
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

    public static void main(String[] args) {
        int[] data = {5, 2, 9, 1};
        System.out.println(Arrays.toString(bubbleSort(data)));
    }
}
