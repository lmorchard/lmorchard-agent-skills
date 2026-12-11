# One terminal clip. Render from this folder: vhs 01-example.tape
Output ../captures/screen-02a.mp4
Set FontSize 24
Source common.tape

Sleep 1s
Type "make something"
Sleep 600ms
Enter
# Wait for the prompt to come back. VHS cuts idle time, so a long run still makes a short clip.
Wait@10m /\$ ?$/
Sleep 3s
