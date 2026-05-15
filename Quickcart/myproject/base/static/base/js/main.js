function copyPhone(phone){
    navigator.clipboard.writeText(phone)
    .then(() => {alert("Phone number copied!")})
    .catch(err => {console.error("Failed to copy:", err);});
}

//###############################################################################################
const items = document.querySelectorAll('.tab-btn');

items.forEach(item => {
    item.addEventListener('click', function() {
        // 1. Remove 'active' class from whoever has it currently
        const currentActive = document.querySelector('.tab-btn.active');
        if (currentActive) {
            currentActive.classList.remove('active');
        }

        // 2. Add 'active' class to the one we just clicked
        this.classList.add('active');
    });
});
//####################################################################################################
const itemsNav = document.querySelectorAll('.nav-btn');

itemsNav.forEach(item => {
    item.addEventListener('click', function() {
        // 1. Remove 'active' class from whoever has it currently
        const currentActive = document.querySelector('.nav-btn.active');
        if (currentActive) {
            currentActive.classList.remove('active');
        }

        // 2. Add 'active' class to the one we just clicked
        this.classList.add('active');
    });
});

//####################################################################################################
function updateActiveNav() {
    const currentPath = window.location.pathname;
    const navLinks = document.querySelectorAll('.nav-item');

    navLinks.forEach(link => {
        // hx-get contains the URL we are looking for
        const linkPath = link.getAttribute('hx-get');
        
        if (linkPath === currentPath) {
            link.classList.add('active');
        } else {
            link.classList.remove('active');
        }
    });
}

// 1. Run on initial page load/refresh
window.addEventListener('DOMContentLoaded', updateActiveNav);

// 2. Run after HTMX updates the URL (since you use hx-push-url="true")
document.addEventListener('htmx:pushedIntoHistory', updateActiveNav);

// 3. Keep your click handler for immediate visual feedback (optional)
document.addEventListener('htmx:beforeSend', function(evt){
    const navItem = evt.detail.elt.closest('.nav-item');
    if (navItem){
        document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
        navItem.classList.add('active');
    }
});
//####################################################################################################
function openModal() {
        document.getElementById("receipt-modal").style.display = "block";
    }

    function closeModal() {
        document.getElementById("receipt-modal").style.display = "none";
    }

    // Close modal if user clicks outside of the image
    window.onclick = function (event) {
        let modal = document.getElementById("receipt-modal");
        if (event.target == modal) {
            closeModal();
        }
    }

 setTimeout(() => {
            const toasts = document.querySelectorAll('.toast');
            toasts.forEach(toast => {
                toast.style.opacity = '0';
                toast.style.transform = 'translateX(20px)';
                setTimeout(() => toast.remove(), 500);
            });
        }, 4000);
//####################################################################################################