// Suite de Fibonacci — version JavaScript (jeu inter-langages)

function fibonacci(n) {
  if (n < 2) {
    return n;
  }
  let previous = 0;
  let current = 1;
  for (let i = 2; i <= n; i++) {
    const following = previous + current;
    previous = current;
    current = following;
  }
  return current;
}
