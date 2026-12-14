"""Generate ten TCP NULL test packets for the isolated SOC lab."""

from scapy.all import *

packet = IP(dst="10.0.50.10")/TCP(dport=80,flags=0)

send(packet, count=10, inter=0.5)
