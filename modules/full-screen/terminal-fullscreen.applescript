tell application "System Events"
	repeat 30 times
		if exists process "Terminal" then
			tell process "Terminal"
				if (count of windows) > 0 then
					if (count of windows) is 1 then
						delay 1
						if not (value of attribute "AXFullScreen" of window 1) then set value of attribute "AXFullScreen" of window 1 to true
					end if
					return
				end if
			end tell
		end if
		delay 0.5
	end repeat
end tell
