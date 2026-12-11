# SIMATIC IOT2050 Web Console User Manual

This manual is intended for field operators and device administrators. It explains how to monitor system status, diagnose faults, and perform maintenance tasks on SIMATIC IOT2050 through the Web Console. Examples are based on a device running Debian GNU/Linux 13. Available features depend on the hardware variant, installed image, and current session privileges.

**First-time use**: Start with Chapter 1 to connect the device and sign in. Once **Overview** opens and the hostname matches your delivery records, the device is ready to use. Viewing system status or logs does not require changing any configuration.

**Already signed in**: Select a task in the table below to jump directly to the relevant section. Menu, field, and button names match the Web Console UI; the arrow `→` indicates sequential navigation.

| Section | Task |
| --- | --- |
| [Chapter 1: Connecting and Signing In](#connect) | Connect Ethernet, create the initial account, or sign in |
| [Chapter 2: Overview](#overview) | Check device model, system time, or resource usage |
| [Chapter 3: Logs](#logs) | Search logs by time range or service name |
| [Chapter 4: Networking](#network) | Inspect interfaces, configure IP addresses, or create virtual networks |
| [Section 4.4: Firewall](#firewall) | Inspect firewall zones or allow a specific host to reach a port |
| [Chapter 5: Accounts](#accounts) | Create accounts, change passwords, or manage groups |
| [Chapter 6: Firmware](#firmware) | Check firmware version, update, or roll back firmware |
| [Chapter 7: Web certificate](#certificate) | View or replace the HTTPS certificate |
| [Chapter 7: Node-RED](#node-red-editor) | Open the Node-RED editor (optional) |
| [Chapter 8: Services](#services) | Inspect or restart services, or create scheduled timers |
| [Chapter 9: Terminal](#terminal) | Run commands on the device |
| [Chapter 10: Troubleshooting and Signing Out](#troubleshooting) | Troubleshoot access issues, report faults, or sign out |

<a name="connect"></a>

## 1. Connecting and Signing In

### 1.1 Connecting a Maintenance PC and Accessing the Console

<p align="center">
  <img src="res/web-pc-ethernet.png" width="720" alt="Maintenance PC connected via an RJ45 Ethernet cable to the lower P1-X1 Ethernet port on the front of the IOT2050."><br>
  <em>Figure 1-1: Direct Ethernet connection between a maintenance PC and SIMATIC IOT2050</em>
</p>

1. **Connect the Ethernet cable.** Plug an RJ45 cable from your maintenance PC into the **P1-X1** port on the IOT2050.
2. **Configure the PC network adapter.** If the device is on a site network, use the assigned site address. For a direct connection to an Example image, set your PC's wired adapter as below (restore your original settings afterward):

   | Parameter | IOT2050 `eno1` (default) | Maintenance PC (example) |
   | --- | --- | --- |
   | IPv4 address | `192.168.200.1` | `192.168.200.2` (unused) |
   | Subnet mask / prefix | `255.255.255.0` (`/24`) | `255.255.255.0` (`/24`) |

3. **Open the Web Console.** Browse to `https://192.168.200.1/` (without `/24`). If the browser warns about a self-signed certificate, confirm the device identity first, then proceed (for example, **Advanced → Proceed**).
4. Follow Section 1.2 if **Create your account** appears, or Section 1.3 if the sign-in screen appears.

### 1.2 First-Time Setup: Creating an Administrator Account

1. Verify the device name in **Host name**. To rename it, use 1–63 ASCII letters, digits, or hyphens (cannot start or end with a hyphen). **User name** can be up to 32 characters, must start with a lowercase letter or underscore, and may contain lowercase letters, digits, underscores, or hyphens; `root` is not allowed.
2. Enter a password in **Password** and re-enter it in **Confirm password**. Verify all items under **Password requirements**: at least 12 characters, at least 3 of 4 character classes (lowercase, uppercase, number, symbol), no more than 3 identical characters in a row, no simple sequential characters, and must not include the username. Even when all local hints pass, the system also checks dictionary words and account information.
3. Select **Save and continue**. If any field is flagged, correct it and submit again. While **Applying your configuration** is shown, keep the page open until the system finishes applying settings and redirects to the sign-in page.
4. If **Automatic redirection did not complete** appears, open the displayed console URL manually in your browser and sign in with the account you just created. This message means automatic redirection failed, not that you need to recreate the account.

<p align="center">
  <img src="res/web-firstboot-account.png" width="460" alt="First-boot onboarding page showing Host name, User name, Password requirements, Confirm password, and Save and continue button."><br>
  <em>Figure 1-2: First-boot onboarding: creating the initial administrator account and password</em>
</p>

### 1.3 Signing In with an Existing Account

Enter your assigned device username and password, then select **Log in**. In **System → Overview**, verify the username and hostname at the top of the page. If this is not the intended device, select **Session → Log out**, verify the address, and sign in again.

<p align="center">
  <img src="res/web-login.png" width="500" alt="Web Console sign-in page with User name, Password, and Log in button."><br>
  <em>Figure 1-3: Web Console sign-in page</em>
</p>

<a name="overview"></a>

## 2. Overview: System Summary

The left navigation bar is grouped under **System** and **Tools**. Type a menu name (such as `Networking`) in **Search** to filter entries; clear the box to restore the full list.

The top-right corner shows your current session privilege level: **Administrative access** means elevated privileges are active; **Limited access** means restricted mode. Routine inspection does not require administrative access.

<p align="center">
  <img src="res/web-overview.png" width="820" alt="Web Console sidebar, session access status, resource usage, and system information."><br>
  <em>Figure 2-1: Routine inspection: (1) Health alerts; (2) Usage resource load; (3) System information</em>
</p>

Follow the order marked in Figure 2-1: check **Health** for alerts first, then review CPU and memory utilization under **Usage**, and verify **Model** and **Up since** under **System information**. To investigate sustained high load, select **View metrics and history**. Before searching logs, verify **Configuration → System time**.

**Asset tag** is an asset-management label and **Machine ID** identifies the OS installation; neither replaces the device order number (MLFB). Mask these identifiers according to site policy before sharing screenshots externally.

### System Configuration and Maintenance Controls

| Control | Description |
| --- | --- |
| **Configuration → Hostname → edit** | Rename the device per site plan and verify on **Overview**. Update DNS records and HTTPS certificates separately if clients connect by hostname. |
| **Configuration → System time** | Set **Time zone** and time sync (**Automatically using NTP** requires NTP server access). Changing time affects log timestamps. |
| **Configuration → Secure shell keys → Show fingerprints** | View SSH host key fingerprints to verify device identity on first SSH connection. (User SSH public keys are added under **Accounts**.) |
| **Domain / Performance profile** | Configure domain membership or performance profiles when supported by the image and required by site policy. |
| **Reboot / Shutdown** | **Reboot** restarts the device; **Reboot dropdown → Shutdown** powers off the OS (use **Session → Log out** to end only your browser session). Run only during a maintenance window with no active firmware tasks. |
| **Edit motd** (banner edit icon) | Edit the login notice banner (for example, maintenance notices) and select **Save changes**. |

### Diagnosing Resource Bottlenecks

Open **Usage → View metrics and history** to inspect real-time metrics by resource:

| Section | What to check |
| --- | --- |
| **CPU** | Current utilization and 1-, 5-, and 15-minute **Load** averages (not percentages). |
| **Memory** | Available RAM and top memory-consuming services (click a service name to inspect it). |
| **Disks** | **Read / Write** I/O activity, filesystem free space, and **View per-disk throughput**. |
| **Network** | Per-interface **In / Out** traffic (`lo` is the local loopback interface, not a physical port). |

> **Note:** Historical graphs require the PCP collection package. If **PCP is missing for metrics history** is displayed, live metrics remain available.

### Top Bar: Help, Theme, and Session SSH Keys

- **Help**: Context-sensitive help for the current page and **About Web Console** version details.
- **Session → Style**: Switch between **Default**, **Light**, and **Dark** themes without changing device settings.
- **Session → SSH keys**: Load SSH keys used by this session to authenticate to other hosts (distinct from **Accounts → Authorized public SSH keys**).

<a name="logs"></a>

## 3. Logs: Searching System Logs

1. Select **Logs**. If filter controls are hidden, select **Toggle filters** to expand them, then choose a time range covering the incident (for example, **Last 24 hours**).
2. Set **Priority** to **Error and above** to show errors and more severe entries. If no entries match, widen the time range or lower the priority threshold. When the source is known, narrow further using **Identifier**.
3. Select an entry to inspect its timestamp, source, and message. Select **Pause** to freeze live updates on screen; the device continues recording logs.

<p align="center">
  <img src="res/web-logs-filter.png" width="820" alt="Log filter bar showing Last 24 hours and Error and above priority."><br>
  <em>Figure 3-1: Log filtering by time range, priority, and source</em>
</p>

**Search by service and time window.** Expand **Filters → Open advanced search**, enter the time range and unit name as shown in Figure 3-2, and select **Search**. Use **Boot** to isolate entries from a specific boot cycle and **Free-form search** to match message text. **Reset** clears filter fields only and does not delete device logs.

<p align="center">
  <img src="res/web-logs-advanced.png" width="820" alt="Advanced search with Since set to -2hours, Until set to -1hour, and Unit set to NetworkManager.service."><br>
  <em>Figure 3-2: Querying NetworkManager error logs from two hours ago to one hour ago</em>
</p>

**Reading event details.** Click a log entry to inspect its fields. `SYSLOG_IDENTIFIER` shows the log tag, `_SYSTEMD_UNIT` shows the associated systemd unit, and `_BOOT_ID` identifies the boot session (available fields vary by source). **Occurrences** indicates repeated message count, not a severity level. When reporting faults, copy only the required fields and avoid sharing full pages that expose host identifiers or process arguments.

<a name="network"></a>

## 4. Networking: Interfaces and Firewall Management

### 4.1 Identifying the Management Interface and Checking Link Status

1. Select **Networking** and locate the interface matching your management IP address in **Interfaces**. On the example device, `192.168.200.1/24` is assigned to `eno1`; do not infer the Linux interface name solely from the housing port label. **Sending** and **Receiving** show live traffic rates, not nominal link speed.
2. Select an interface name (such as **eno1**) to view details. Unused interfaces without an address or showing **Not available** do not indicate a fault on the active management port.
3. Return to **Networking** to check **Firewall** status and **Network logs**. Select **View all logs** for full network events.

<p align="center">
  <img src="res/web-network-interfaces.png" width="820" alt="Interfaces table showing management interface name, IP address, and live send/receive rates."><br>
  <em>Figure 4-1: Network interfaces: management port, IP address, and traffic rates</em>
</p>

### 4.2 Configuring Interface Addresses, DNS, and Routes

> **Warning:** Changing the active management interface can immediately drop your Web Console session. Record the current IP settings and prepare an alternate management or local recovery path before saving changes.

1. Select the target interface in **Interfaces**. Check **Status** (active IP), **Carrier** (link state/speed), and **Connect automatically**.
2. Select **IPv4 → edit**. Choose **Automatic** (DHCP) or **Manual** (static IP) and enter the **device's** address as shown in Figure 4-2 (not the maintenance PC's address).
3. Configure **DNS**, **DNS search domains**, and **Routes** in the same dialog if needed. Configure IPv6 via **IPv6 → edit**, and leave **MTU** on **Automatic** unless specified.
4. Select **Save**, reconnect using the new address, and verify **Status**, target subnet reachability, and DNS resolution.

<p align="center">
  <img src="res/web-ipv4-manual.png" width="820" alt="IPv4 settings dialog in Manual mode: (1) Address, (2) Prefix length or netmask, (3) Gateway."><br>
  <em>Figure 4-2: (1) Device IP address; (2) Prefix length (24 equals 255.255.255.0); (3) Gateway per site plan</em>
</p>

> **Note:** For standard management, use **Automatic** or **Manual** (avoid **Link local**, **Shared**, or **Disabled** on your active management port). The interface detail page also includes an interface enable/disable switch and an **Ethernet MAC** dialog (click the displayed MAC address); changing either can interrupt connectivity or DHCP reservations.

### 4.3 Creating Virtual Network Connections

In **Networking → Interfaces**, select the required connection type. Adding an active management interface to a bond, team, or bridge can drop your current session.

| Action | Use case and key fields |
| --- | --- |
| **Add VPN** | WireGuard tunnel: set **Name**, local tunnel address, and listen port; under **Add peer**, enter the peer's **Public key** (never a private key), **Endpoint**, and routed **Allowed IPs**. |
| **Add bond** | Aggregate physical interfaces (**Interfaces**, **Mode**; **802.3ad** requires matching switch LACP). |
| **Add team** | Interface team (**Ports**, **Runner**, **Link watch**). Do not assign a port to both a bond and a team. |
| **Add bridge** | Layer 2 bridge (**Ports**, **STP**). Never bridge an isolated production network directly to management. |
| **Add VLAN** | VLAN sub-interface (**Parent**, **VLAN ID**, **Name**). Assign an IP address separately after creation. |

Select **Add**, confirm the new interface in **Interfaces**, and verify connectivity to its target network.

<a name="firewall"></a>

### 4.4 Viewing and Managing the Firewall

**Viewing rules.** In **Networking → Firewall**, select **Edit rules and zones**. **Enabled** controls the entire firewall, not an individual rule. Each zone lists its bound **Interface**, **Allowed addresses**, and permitted services and TCP/UDP ports. Expand a service row to view details.

<p align="center">
  <img src="res/web-firewall-zones.png" width="820" alt="Firewall details page showing Enabled status, active zone, interface, allowed addresses, and permitted services/ports."><br>
  <em>Figure 4-3: Firewall: verifying interfaces, allowed sources, and inbound services per zone</em>
</p>

For example, **Public zone** in Figure 4-3 is bound to `eno1`, `ssh` permits TCP 22, and **Additional ports** lists other open ports. This reflects the example test device and is not a universal template. An open firewall port does not mean the corresponding application is running.

**Allowing services in a zone (administrator)**

1. Confirm the required interface, source subnet, protocol, and port. Check **Allowed addresses** on the target zone first; if it shows **Entire subnet**, do not assume the zone restricts access to a single maintenance PC.
2. Select **Add services** in the target zone. For predefined services, choose **Services**, locate and check the service, verify its ports, and select **Add services**.
3. For custom ports, choose **Custom ports** and enter port numbers under TCP or UDP as shown in Figure 4-4. **Add ports** reloads `firewalld`, which discards non-persistent runtime-only rules. Select **Cancel** when only viewing.
4. Return to the zone to confirm the rule, then test from an approved management host using the real client. If connection fails, check the listening port and network path—do not disable the firewall to troubleshoot.

<p align="center">
  <img src="res/web-firewall-custom-ports.png" width="820" alt="Custom ports dialog with TCP, UDP, ID, and Description fields and a reload warning banner."><br>
  <em>Figure 4-4: Custom ports: rules apply to the selected zone and do not automatically restrict access to one PC</em>
</p>

**Adding a zone.** Select **Add new zone** and review **Trust level** and **Included services**. The dialog notes that the `cockpit` service is automatically included; do not assume **None** means no services are allowed. Select interfaces and source addresses per site policy, ensure backup management access is ready, and select **Add zone**. Verify that your HTTPS management URL remains reachable afterward.

**Removing access.** Confirm the service does not carry your current management session, then remove it from its service row and verify both the zone list and management connectivity. Do not use **Delete** in the zone header menu—that deletes the entire zone rather than a single service.

> **Note:** To restrict a custom port (such as Node-RED TCP `1880`) to a specific management PC or subnet instead of the entire public zone, create a dedicated zone with **Allowed addresses → Range** or contact your administrator.

<a name="accounts"></a>

## 5. Accounts: Device Users and Groups

1. Select **System → Accounts**. Locate the row labeled **Your account**, which identifies your current sign-in account.
2. Review **Username**, **Group**, **ID**, and **Last active**.
3. Group membership is distinct from session privilege mode. Even if an account belongs to `sudo`, the session may still be in **Limited access** mode. Verify the top-right privilege status before administrative tasks—you do not need to create a new account to elevate privileges.

<p align="center">
  <img src="res/web-accounts.png" width="820" alt="Accounts table highlighting Your account, activity status, and group memberships."><br>
  <em>Figure 5-1: Accounts list: current account marker and group memberships</em>
</p>

### Creating Accounts and Managing Login Credentials

**Create an account.** An administrator selects **Create new account** and enters **Full name** and **User name**. For password login, select **Use password**, enter and confirm the password, and optionally check **Require password change on first login**. Select **Create**, then verify the new account in the list. Before selecting **Disallow password authentication**, ensure another approved login method is configured.

<p align="center">
  <img src="res/web-account-create.png" width="820" alt="Create new account dialog showing Full name, User name, Home directory, Shell, User ID, Authentication, and password fields."><br>
  <em>Figure 5-2: Creating an account: entering username and selecting authentication method</em>
</p>

**Maintain an existing account.** Select the target username from the list, then use the controls marked in Figure 5-3.

<p align="center">
  <img src="res/web-account-details.png" width="820" alt="Account details page: (1) Groups, (2) Set password, (3) Authorized public SSH keys."><br>
  <em>Figure 5-3: Three common maintenance controls on the account details page</em>
</p>

| Task | Control and verification |
| --- | --- |
| (1) Adjust groups | Select groups under **Groups** according to role permissions, then have the user sign in again to verify. To create a group, return to **Accounts → Create new group**, enter the name, and verify its ID. |
| (2) Manage password | **Set password** sets a password; **Force change** requires the user to change it. Use **Login history** to review available login records. |
| (3) Authorize SSH login | Select **Authorized public SSH keys → Add key** and add only the user's **public** key, then verify via a separate SSH session. Never upload a private key. |

- **Additional account options**: **Home directory**, **Shell**, account expiration, and password expiration can be viewed or edited on the details page. Before disabling password login or changing **Shell**, ensure another approved login method works.
- **Row Actions menu** (on the accounts table): **Edit user**, **Log user out** (ends sessions only), **Lock account** (does not terminate active sessions or revoke SSH keys), and **Delete account**. Always keep an independent administrator account working.

<a name="firmware"></a>

## 6. Firmware: Checking and Updating Firmware

> **Warning:** Never power off or reset the device while firmware is being written or rolled back. Perform updates only during a maintenance window with stable power.

> **Privilege requirement:** If **Firmware** or **Device Admin** reports insufficient permissions, select **Limited access** in the top-right bar to switch to **Administrative access**, then select **Refresh**.

1. Select **System → Firmware → Refresh** to check device identity, current boot firmware version, and the listed default package. (This page updates boot-chain firmware, not Debian OS packages.)
2. Verify package compatibility before updating. A listed default package name does not guarantee compatibility—if the page reports no compatible image, do not start the update. To use an approved custom package, select **Custom firmware package → Choose file**.
3. Select **Update**, confirm the device and package details, and monitor progress in the task panel. If your browser disconnects, sign back in and check the existing task status before taking any action.
4. Select **Reboot now** only if requested by the completed task, then sign back in and select **Refresh** to verify the new version. If a boot firmware update fails or shows **Interrupted**, keep power on, record the task details, and contact support—do not reboot or retry until reviewed.

<p align="center">
  <img src="res/web-firmware-center.png" width="820" alt="Firmware Center card showing default firmware package and custom firmware package file picker."><br>
  <em>Figure 6-1: Default firmware package and custom firmware package selector</em>
</p>

**Rollback.** When a verified local backup exists, the **Firmware** card shows **Rollback**. Confirm the prompt, reboot if requested, and re-verify the version. Rollback cannot cancel an active task and does not restore Debian OS files or user configurations.

## 7. Device Admin: HTTPS Certificates and Optional Applications

<a name="certificate"></a>

### Viewing or Replacing the Web Certificate

1. Select **Device Admin → Web certificate → Refresh** to inspect the current certificate. Inspection requires no file selection.
2. Prepare a PEM-encoded certificate or full certificate chain (**max 512 KiB**) and its matching unencrypted PEM private key (**max 256 KiB**). For browser trust, use a certificate issued by a trusted CA whose Subject Alternative Name (SAN) includes the hostname or IP address used in the browser.
3. Over a verified management connection, select the certificate/chain under **Certificate or full chain** and the matching key under **Private key**. The certificate already contains the public key—do not upload a separate public-key file. Installation reloads the HTTPS gateway; confirm device and files before selecting **Install certificate**.
4. Reopen the Web Console using the address listed in the certificate and check certificate trust in the browser. If warnings persist, check the URL, validity period, and full certificate chain.

<p align="center">
  <img src="res/web-certificate.png" width="820" alt="Web certificate form with Certificate or full chain and Private key file pickers."><br>
  <em>Figure 7-1: Web certificate: certificate chain and private key file selectors</em>
</p>

**Checking the active certificate.** **Subject** identifies the entity, **Issuer** identifies the CA, **Validity** shows the valid period, and **SHA-256 fingerprint** can be compared against a trusted fingerprint from your administrator. **State: Active** means the device is serving the certificate, not that your browser trusts it. If marked **Self-signed certificate**, verify device identity first; do not refresh repeatedly or reinstall the same certificate to clear trust warnings.

<a name="node-red-editor"></a>

### Opening the Node-RED Editor (Optional)

Manage the flow editor under **Device Admin → Node-RED** on devices with Node-RED installed. If the access password is already set and the service shows **Running**, start at Step 2.

**Step 1: Set the editor password (first-time use).** Enable administrative access and expand **Access password**. Note the username shown under **Account**, enter and confirm a new password, and select **Save password**. The status changes to **Set**. This password is independent of the Web Console password and is enforced by the Node-RED PAM policy (at least 12 characters, at least 3 character classes, dictionary check, and no reuse of recent passwords).

<p align="center">
  <img src="res/web-node-red.png" width="820" alt="Node-RED card in Device Admin showing Stopped status and Access password setup."><br>
  <em>Figure 7-2: Node-RED first-time setup: service status and access password</em>
</p>

**Step 2: Open the editor.** If the service is stopped, select **Start**. Once the status shows **Running**, select **Open editor ↗** on the right side of the card (default URL: `https://192.168.200.1:1880/admin/`).

<p align="center">
  <img src="res/web-node-red-open-editor.png" width="820" alt="Node-RED card showing Running status with the Open editor link on the right."><br>
  <em>Figure 7-3: Open editor link when Node-RED is running</em>
</p>

**Step 3: Sign in and verify.** Enter the username from **Account** and your Node-RED password, then select **Login**. On first sign-in, **Enable Update Notifications** may appear; if anonymous update checks are not allowed on your site, select **No, do not enable notifications** (this can be changed later in **User Settings**). Seeing the **Flow 1** canvas or existing flows confirms editor access—do not click **Deploy** just to verify access.

<p align="center">
  <img src="res/web-node-red-editor.png" width="820" alt="Node-RED editor workspace with node palette on the left, Flow 1 canvas in the center, info sidebar on the right, and Deploy button at the top."><br>
  <em>Figure 7-4: Node-RED editor workspace</em>
</p>

**Workspace overview.** Browse available nodes in the left palette, wire flows on the center canvas, and view node help or debug messages in the right sidebar. **Deploy** applies changes to the live runtime and can affect running flows.

**Pre-installed nodes and Dashboard.** The Example image includes nodes such as OPC UA, Modbus, S7, serial port, and Dashboard 2.0 (exact packages depend on your delivered image). Pre-installed nodes do not deploy sample business flows or dashboards; an empty canvas on first login is normal. Online palette installation is disabled in the managed profile—contact your image maintainer to add nodes.

**Port and startup settings.** **HTTPS port** defaults to `1880` and accepts `1024–65535`, excluding internal port `1881`. After changing the port, select **Save port**, update firewall rules (Section 4.4), and reconnect via **Open editor**. **Start on boot** controls autostart; **Start / Stop** controls the running service. Stopping the service interrupts active flows.

| Symptom | Resolution |
| --- | --- |
| Status is **Running**, but **Open editor** is not shown | Wait for any in-progress operation to finish and select **Refresh**. The link also requires the HTTPS gateway to be active and a port configured; if still missing, record any status or error message for an administrator. |
| Console works, but **Open editor** times out before the login page | **Running** only confirms the service is up. Verify the URL is `https://<device-ip>:<saved-port>/admin/`, then check the network path and firewall source rule (Section 4.4). Password authentication has not occurred yet—do not reset the password. |
| Node-RED login page opens, but login is rejected | Network connectivity is working. Verify the username in **Access password → Account** and enter the independent Node-RED password, not the Web Console password. Repeated failed logins can trigger temporary lockout (by default, 5 consecutive failures within 15 minutes lock access for 15 minutes). Do not widen firewall rules to troubleshoot credential errors. |

<a name="services"></a>

## 8. Services: Checking System and User Units

The console refers to systemd-managed services, timers, sockets, targets, and paths collectively as "units". To check whether a program is running, select the **Services** tab—no startup settings need to be changed.

1. Select **System → Services** in the left sidebar. Choose **System** for system-wide services or **User** for services of the current user.
2. Open the target service and check both its current runtime state and startup policy as shown in Figure 8-1.
3. If the state is unexpected, note the unit name and timestamp, then inspect **Logs** for that period. Checking status does not require stopping or restarting the service.

<p align="center">
  <img src="res/web-service-status.png" width="820" alt="Service details showing (1) Running state and (2) Automatically starts policy."><br>
  <em>Figure 8-1: (1) Running: service is currently active; (2) Automatically starts: enabled at boot</em>
</p>

### Managing Services and Other Unit Types

Use **Filter by name or description**, **Active state**, and **File state** to locate a unit. Besides **Services** and **Timers**, tabs are available for **Targets** (unit groups), **Sockets** (on-demand listeners), and **Paths** (file-triggered units).

In a unit's details, select **Show more relationships** for dependencies or review **Service logs**. Available actions depend on unit type, state, and privileges:

| Action | Effect and verification |
| --- | --- |
| **Start / Stop / Restart / Reload** | Start, stop, restart, or reload configuration (**Reload** appears only when supported). Check **Status** and recent logs afterward. |
| Autostart toggle | Controls boot startup policy (**Automatically starts**). |
| **Disallow running (mask)** | Blocks the unit from starting manually or via dependencies. Use **Stop**, not mask, for a temporary stop. |
| **Pin unit** | Pins a unit for quick access without changing its state. |

### Creating and Verifying Scheduled Timers

1. In **Services**, select **System → Timers** and check by name or description whether an equivalent timer already exists. On the current device, **User → Timers** lists user timers but does not provide a **Create timer** button.
2. Select **Create timer** and enter **Name**, **Description**, and **Command**. Use only approved commands safe for unattended execution; never put passwords in command arguments.
3. Under **Trigger**, choose **At specific time** or **After system boot**. Configure the time or delay and **Repeat** schedule (for example, verify **Daily**, **Run at**, and the device time zone for daily jobs).
4. Select **Save**. Confirm **Next run** in the list; once the scheduled time passes, check **Last trigger** and the associated service logs. A triggered timer does not guarantee the command succeeded. Select **Cancel** when only viewing the dialog.

<p align="center">
  <img src="res/web-create-timer.png" width="820" alt="Create timer dialog showing Name, Description, Command, Trigger, Repeat, and Run at fields."><br>
  <em>Figure 8-2: Timers: creating a scheduled timer</em>
</p>

<a name="terminal"></a>

## 9. Terminal: Device Command-Line Console

1. Select **Terminal** under **Tools** in the left sidebar and wait for the shell prompt. Commands execute on the IOT2050, not on your maintenance PC.
2. Run `whoami` and press Enter to confirm the active username before executing maintenance commands.
3. Return to **Overview** via the sidebar when done. Navigating away does not end your Web Console session; see Chapter 10 to sign out.

**Toolbar.** **Font size** adjusts text size and **Appearance** changes the color scheme. **Reset** resets the terminal display state—it does not undo commands or factory-reset the device.

<p align="center">
  <img src="res/web-terminal.png" width="820" alt="Device terminal running the whoami command with the returned username masked."><br>
  <em>Figure 9-1: Device terminal: command prompt and username check</em>
</p>

<a name="troubleshooting"></a>

## 10. Troubleshooting and Signing Out

| Symptom | Check and resolution |
| --- | --- |
| Cannot reach the sign-in page | Verify the management Ethernet port, maintenance PC IP address and subnet mask, and the HTTPS URL. `192.168.200.1` is the Example image default; BSP images do not preconfigure networking. |
| Sign-in page appears instead of first-boot onboarding | Already-initialized devices go straight to the sign-in page; some development images omit onboarding. Confirm credentials with your delivery contact—do not reset the device. |
| Console sign-in works, but Node-RED will not open or rejects login | If the editor login page never loads, check service status, port, and firewall rules; if the login page loads, check the Node-RED username and independent password. See [Chapter 7: Node-RED](#node-red-editor). |
| Insufficient permissions or disabled controls | Check your account and the top-right privilege mode. Contact an administrator if your account lacks privileges; after authenticating for **Administrative access**, select **Refresh** on the target page. |
| **Ooops!** appears in the top bar | Select it to read the **Unexpected error** details. This indicates a Web Console UI error, not that the device has halted or a firmware write has failed. Record the page and time, save any unsaved notes, and reload the browser. For submitted maintenance tasks, inspect the existing task status after reconnecting rather than resubmitting. |
| **Node-RED** tab is missing | Verify **Administrative access** is enabled under **Device Admin**, then confirm whether your delivered image includes Node-RED. |

**Reporting a fault**: Include the device model, OS version, incident timestamp and time zone, navigation path, expected vs. actual result, and sanitized error text. Never share passwords, private keys, or full user lists.

**Signing out**: Select **Session → Log out** in the top-right corner and confirm the browser returns to the sign-in page before closing the tab.

**Downloading Open-Source Software (OSS) disclosures (when bundled)**: If your delivered image includes an OSS Clearing archive, navigate to `/oss` on the same device HTTPS origin (for example, `https://192.168.200.1/oss`) to download it. This URL is not listed in the sidebar. If the image was built without the archive, request the disclosure package from your supplier.
