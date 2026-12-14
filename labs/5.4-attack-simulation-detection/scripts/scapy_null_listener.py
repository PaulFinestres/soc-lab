"""Capture the TCP test traffic and display its header fields."""

from scapy.all import IP, TCP, sniff

if __name__ == "__main__":
    packets = sniff(
        filter="tcp and src host 172.20.20.100 and dst host 10.0.50.10 and dst port 80",
        count=10,
        timeout=30,
    )

    for packet in packets:
        print(
            f"{packet[IP].src}:{packet[TCP].sport} > "
            f"{packet[IP].dst}:{packet[TCP].dport} "
            f"Flags={int(packet[TCP].flags)}"
        )
