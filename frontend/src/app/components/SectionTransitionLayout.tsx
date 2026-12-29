import { Outlet, useLocation } from 'react-router';
import { motion, useReducedMotion } from 'motion/react';

export function SectionTransitionLayout() {
  const location = useLocation();
  const reduceMotion = useReducedMotion();

  return (
    <motion.div
      key={location.pathname}
      initial={{ opacity: reduceMotion ? 1 : 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: reduceMotion ? 0 : 0.22 }}
    >
      <Outlet />
    </motion.div>
  );
}
