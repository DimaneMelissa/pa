void tri_bulles(int valeurs[], int n) {
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n - i - 1; j++) {
            if (valeurs[j] > valeurs[j + 1]) {
                int temp = valeurs[j];
                valeurs[j] = valeurs[j + 1];
                valeurs[j + 1] = temp;
            }
        }
    }
}
