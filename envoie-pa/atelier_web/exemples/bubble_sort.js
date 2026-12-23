function triBolles(valeurs) {
    const n = valeurs.length;
    for (let i = 0; i < n; i++) {
        for (let j = 0; j < n - i - 1; j++) {
            if (valeurs[j] > valeurs[j + 1]) {
                let temp = valeurs[j];
                valeurs[j] = valeurs[j + 1];
                valeurs[j + 1] = temp;
            }
        }
    }
    return valeurs;
}
