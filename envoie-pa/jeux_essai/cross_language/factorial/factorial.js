// Factorielle récursive — version JavaScript (jeu inter-langages)

function factorial(n) {
  if (n <= 1) {
    return 1;
  }
  return n * factorial(n - 1);
}
