package main

/*
#include <stdlib.h>
*/
import "C"
import "unsafe"

//export loomphoneDispatch
func loomphoneDispatch(raw *C.char, size C.int) *C.char {
	if raw == nil || size < 1 || size > 110592 {
		return nil
	}
	return C.CString(dispatch(C.GoBytes(unsafe.Pointer(raw), size)))
}
