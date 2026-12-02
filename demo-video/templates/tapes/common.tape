# Shared look for terminal clips. Each clip tape does: Source common.tape
Set Shell zsh
Set Width 1920
Set Height 1080
Set FontSize 24
Set Padding 40
Set Theme "Catppuccin Mocha"
Set TypingSpeed 45ms
Set WindowBar Colorful

# Off camera: working folder, env setup, short prompt, clear screen.
# env.sh sets PS1 (for example PS1='%F{cyan}%1~%f $ '), exports what the commands
# need, and ends with `clear`. Unset CLAUDECODE there: some tools go quiet under an agent.
Hide
Type "source ../env.sh"
Enter
Sleep 2s
Show
