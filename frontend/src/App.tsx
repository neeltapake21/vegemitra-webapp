import React, { useState } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { CartProvider } from './context/CartContext';
import { Navbar } from './components/Navbar';
import { Footer } from './components/Footer';
import { AuthModal } from './components/AuthModal';
import { HomePage } from './pages/HomePage';
import { CartCheckoutPage } from './pages/CartCheckoutPage';
import { CustomerOrdersPage } from './pages/CustomerOrdersPage';
import { PrepPartnerDashboard } from './pages/PrepPartnerDashboard';
import { DeliveryPartnerDashboard } from './pages/DeliveryPartnerDashboard';
import { AdminDashboard } from './pages/AdminDashboard';

function AppShell() {
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [searchQuery, setSearchQuery] = useState('');

  const openAuth = (mode: 'login' | 'register' = 'login') => {
    setAuthMode(mode);
    setAuthModalOpen(true);
  };

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar
        onOpenAuth={openAuth}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
      />
      <main className="flex-1">
        <Routes>
          <Route
            path="/"
            element={<HomePage searchQuery={searchQuery} onSearchChange={setSearchQuery} />}
          />
          <Route
            path="/vegetable/:slug"
            element={<HomePage searchQuery={searchQuery} onSearchChange={setSearchQuery} />}
          />
          <Route path="/cart" element={<CartCheckoutPage onOpenAuth={openAuth} />} />
          <Route path="/checkout" element={<CartCheckoutPage onOpenAuth={openAuth} />} />
          <Route path="/orders" element={<CustomerOrdersPage onOpenAuth={openAuth} />} />
          <Route path="/orders/:orderId" element={<CustomerOrdersPage onOpenAuth={openAuth} />} />
          <Route path="/prep" element={<PrepPartnerDashboard onOpenAuth={openAuth} />} />
          <Route path="/delivery" element={<DeliveryPartnerDashboard onOpenAuth={openAuth} />} />
          <Route path="/admin" element={<AdminDashboard onOpenAuth={openAuth} />} />
        </Routes>
      </main>
      <Footer />
      <AuthModal
        open={authModalOpen}
        initialMode={authMode}
        onClose={() => setAuthModalOpen(false)}
      />
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <CartProvider>
          <AppShell />
        </CartProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
