// Android-only adapter for Pion stdnet. The phone binds a UDP mux to the
// system-selected source for each family. Do not enumerate other interfaces,
// open netlink sockets or use private net.zoneCache linknames on Android.
package anet

import "net"

func Interfaces() ([]net.Interface, error)                           { return nil, nil }
func InterfaceAddrsByInterface(_ *net.Interface) ([]net.Addr, error) { return nil, nil }
