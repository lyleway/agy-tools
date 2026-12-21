export EDITOR=vim

# >>> agy-bar proxy >>>
agy() {
  if [ -x "$HOME/.local/bin/agy-bar" ]; then
    "$HOME/.local/bin/agy-bar" run --from-hook -- "$@"
  else
    command agy "$@"
  fi
}
# <<< agy-bar proxy <<<
