// Tablet Mode: the wide layout starts at this width, unless the person forces the phone layout on this device.
const MIN = '(min-width: 960px)';
const KEY = 'fb.layout';

export const layout = $state({ wide: false, phone: false });

function update() {
	layout.wide = !layout.phone && matchMedia(MIN).matches;
	// CSS of each screen reads this attribute
	document.documentElement.toggleAttribute('data-wide', layout.wide);
}

export function initLayout() {
	try {
		layout.phone = localStorage.getItem(KEY) === 'phone';
	} catch {
		/* default: automatic */
	}
	matchMedia(MIN).addEventListener('change', update);
	update();
}

export function setPhoneLayout(phone: boolean) {
	layout.phone = phone;
	try {
		localStorage.setItem(KEY, phone ? 'phone' : 'auto');
	} catch {
		/* this visit only */
	}
	update();
}
