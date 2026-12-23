// Tri à bulles — version JavaScript (jeu inter-langages)

function bubbleSort(values) {
  const n = values.length;
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n - i - 1; j++) {
      if (values[j] > values[j + 1]) {
        const temp = values[j];
        values[j] = values[j + 1];
        values[j + 1] = temp;
      }
    }
  }
  return values;
}
