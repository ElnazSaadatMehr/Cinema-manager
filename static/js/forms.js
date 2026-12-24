// Native validation otherwise follows the browser language instead of the site.
if (document.documentElement.lang === 'fa') {
    document.addEventListener('invalid', event => {
        const field = event.target;
        const v = field.validity;
        field.setCustomValidity(
            v.valueMissing ? 'این فیلد را پر کنید.' :
            v.typeMismatch && field.type === 'email' ? 'نشانی ایمیل معتبر وارد کنید.' :
            v.tooShort ? `حداقل ${field.minLength.toLocaleString('fa')} نویسه وارد کنید.` :
            v.rangeOverflow ? `حداکثر مقدار مجاز ${Number(field.max).toLocaleString('fa')} است.` :
            v.rangeUnderflow ? `حداقل مقدار مجاز ${Number(field.min).toLocaleString('fa')} است.` :
            'مقدار معتبر وارد کنید.'
        );
    }, true);
    document.addEventListener('input', event => event.target.setCustomValidity?.(''));
}
