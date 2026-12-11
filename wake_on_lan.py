"""Discover local adapters and send bounded LAN-only magic packets."""
import ipaddress
import json
import re
import socket
import subprocess
import sys
import time


def normalize_adapter(item):
    if not isinstance(item, dict):
        raise ValueError('Invalid network adapter')
    mac = re.sub('[:-]', '', str(item.get('mac', ''))).upper()
    if not re.fullmatch('[0-9A-F]{12}', mac) or int(mac[:2], 16) & 1 or mac == '000000000000':
        raise ValueError('Invalid hardware address')
    address = ipaddress.IPv4Address(item.get('ip', ''))
    prefix = item.get('prefix')
    if (type(prefix) is not int or not 8 <= prefix <= 30 or not address.is_private
            or address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified):
        raise ValueError('Wake-on-LAN requires a local IPv4 network')
    network = ipaddress.IPv4Network(f'{address}/{prefix}', strict=False)
    if address in (network.network_address, network.broadcast_address):
        raise ValueError('Invalid adapter address')
    return {'mac': mac, 'ip': str(address), 'prefix': prefix,
            'wake': str(item.get('wake', 'Unknown'))[:30]}


def adapters():
    if sys.platform != 'win32':
        return []
    # Read-only inventory; never change NIC power settings or restart adapters.
    script = """$ErrorActionPreference='Stop'; $rows=@();
    foreach($a in @(Get-NetAdapter -Physical | Where-Object Status -eq 'Up')) {
      $wake='Unknown'; try {$wake=[string]($a | Get-NetAdapterPowerManagement -ErrorAction Stop).WakeOnMagicPacket} catch {}
      foreach($ip in @(Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue)) {
        $rows+=@{mac=$a.MacAddress;ip=$ip.IPAddress;prefix=[int]$ip.PrefixLength;wake=$wake}
      }
    }; ConvertTo-Json -InputObject $rows -Compress"""
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                            capture_output=True, text=True, timeout=12,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
    found = json.loads(result.stdout)
    output = []
    for item in found[:16]:
        try: output.append(normalize_adapter(item))
        except (ValueError, TypeError): pass
    return output[:6]


def magic_packet(mac):
    value = re.sub('[:-]', '', str(mac)).upper()
    if not re.fullmatch('[0-9A-F]{12}', value) or int(value[:2], 16) & 1 or value == '000000000000':
        raise ValueError('Invalid hardware address')
    return b'\xff' * 6 + bytes.fromhex(value) * 16


def send_wake(targets, local):
    if not isinstance(targets, list) or not 1 <= len(targets) <= 6:
        raise ValueError('Missing target adapters')
    delivered = set()
    for target in map(normalize_adapter, targets):
        target_net = ipaddress.IPv4Network(f"{target['ip']}/{target['prefix']}", strict=False)
        for source in map(normalize_adapter, local):
            source_net = ipaddress.IPv4Network(f"{source['ip']}/{source['prefix']}", strict=False)
            if source_net != target_net or (source['ip'], target['mac']) in delivered:
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.settimeout(1)
                sock.bind((source['ip'], 0))
                packet = magic_packet(target['mac'])
                for _ in range(3):
                    sock.sendto(packet, (str(source_net.broadcast_address), 9))
            delivered.add((source['ip'], target['mac']))
    if not delivered:
        raise ValueError('No matching local network; reconnect the relay on the target LAN')
    return len(delivered)


def inventory_worker(agent):
    while not agent.stop.is_set():
        try:
            agent.wake_adapters = adapters()
            agent.wake_error = None
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            agent.wake_adapters = []
            agent.wake_error = 'Adapter discovery: '+type(exc).__name__
        agent.stop.wait(60)


def handle_wake(agent, packet, request):
    if not agent.approved or agent.demo or not isinstance(packet, dict):
        return
    if type(packet.get('expires')) not in (int, float) or not time.time() <= packet['expires'] <= time.time()+35:
        return
    result = {'target': packet.get('target'), 'request_id': packet.get('request_id')}
    try:
        result['sent'] = send_wake(packet.get('adapters'), agent.wake_adapters)
    except (ValueError, TypeError, OSError) as exc:
        result['error'] = str(exc)[:200]
    cfg = agent.config
    request(cfg['url'], '/api/agent/wake-result', result, cfg['secret'], cfg['id'])
