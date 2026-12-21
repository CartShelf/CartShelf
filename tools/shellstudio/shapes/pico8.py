"""PICO-8 cart: the thin black frame round the square screen (the label), drawn after the label so the frame
stays crisp and the screen keeps its full size (lit.shape_hook)."""
import pygame


def albedo(cart, alb, mm, rect):
    lab = rect(cart.spec["label"]["rect"])
    pygame.draw.rect(alb, (0, 4, 8, 255), lab.inflate(mm(0.5), mm(0.5)), max(1, mm(0.25)))
