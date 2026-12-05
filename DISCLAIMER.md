# Disclaimer

**No affiliation.** This project (the API notes, the Python client, the MCP server and the Home Assistant integration
"UniFi Connect Signage") is an independent community project. It is not made, sponsored, endorsed, reviewed or
supported by Ubiquiti Inc. Do not contact Ubiquiti or your reseller about this software.

**Trademarks.** UniFi, UniFi Connect, UniFi OS and Display Cast are trademarks of Ubiquiti Inc. They are used here only
to say which products this software works with (nominative use). The Home Assistant integration's icon and logo show
the UniFi Connect mark for the same reason: the icon is the UniFi Connect image from the Home Assistant brands
repository with the word "Connect" added under the mark, and the logo puts the UniFi wordmark from that repository
next to the word "Connect". They do not mean
that Ubiquiti endorses this project. No product images or firmware of Ubiquiti are included or distributed.

**Copyright.** All code here is written for this project and published under the MIT licence (see LICENSE). Paths,
field names and protocol details are described only as far as needed for interoperability with equipment you own or
manage. Projects that inspired this work are credited in CREDITS.md.

**Undocumented API.** Ubiquiti publishes no API for UniFi Connect. This software uses the same calls as the Connect web
app. Any Connect or firmware update can change or break them. After an update, test on one screen first.

**No warranty, own risk.** The software is provided "as is", without warranty of any kind (see LICENSE). Changing
playlists, layouts, automations or screen settings changes what people see on your screens. The MCP server shows every
change as a preview and only carries it out after an explicit yes; you remain responsible for what you confirm.

**Not for critical use.** Do not rely on this software for safety, emergency or other critical messages.

**Privacy.** The software runs locally and sends nothing to the authors or to any third party. Media you upload may show
people; you are responsible for having the right to show them.

**Security.** Use a local UniFi OS account with rights on Connect only, not your owner account. Store its password only
in Home Assistant or another secret store, never in scripts or repositories.
